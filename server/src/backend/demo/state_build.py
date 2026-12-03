"""State Block builder — Jeff's working memory (docs/JEFF_OVERHAUL.md §5).

Copied from Velm-Main ``services/sts-engine/src/sts_engine_service/flows/state_build.py``.
``assemble_state_block`` and its helpers are VERBATIM; only
``build_and_persist_user_state`` is adapted for the standalone demo: it takes a
session factory instead of the worker's ``FlowDeps``, and it does not
``SET LOCAL ROLE sts_rw`` (the demo database has no per-service roles).

Original docstring follows.

Pipeline stage 5: runs at the tail of every ``recompute_and_persist`` (the
SQS recompute, midnight refresh, payday, and rollover flows all funnel
through it), so the block is current within seconds of new data landing.
Pure read + serialize over tables the pipeline already maintains, upserted
into ``app.user_state`` — one row per user, read by the backend chat route
every Jeff turn.

Fail-open by contract: a state-build failure never fails the recompute (the
STS result is already persisted; Jeff serves the previous block until the
next run). The caller wraps this in try/except.

Every dollar figure is serialized as an exact 2-dp string — the
numeric-fidelity eval extracts numbers from Jeff's answers and matches them
against this block verbatim, so no float drift is tolerable here.
"""

from __future__ import annotations

import uuid
from collections.abc import Iterable
from datetime import UTC, date, datetime, timedelta
from decimal import Decimal
from typing import Any

import structlog
from api_contracts.categories import SpendClass, spend_class
from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from backend.demo.serialization import json_encode

logger = structlog.get_logger(__name__)

# Caps keep the block near its ~550-token budget (JEFF_OVERHAUL §5).
MAX_TREND_CATEGORIES = 8
MAX_FLAGS = 6
MAX_GOALS = 6
BILL_LOOKAHEAD_DAYS = 5


def _money(value: Any) -> str:
    """Exact 2-dp string. Decimal in, Decimal-quantized string out."""
    return str(Decimal(str(value)).quantize(Decimal("0.01")))


def _month_id(day: date) -> str:
    return f"{day.year:04d}-{day.month:02d}"


def _months_back(day: date, n: int) -> str:
    """The 'YYYY-MM' id of the month n months before day's month."""
    year, month = day.year, day.month - n
    while month < 1:
        month += 12
        year -= 1
    return f"{year:04d}-{month:02d}"


def split_outflow(rows: Iterable[tuple[str, Any]]) -> dict[SpendClass, Decimal]:
    """Total this month's outflow per :class:`SpendClass`.

    ``rows`` is ``(category, net_spend)`` pairs (extra tuple elements ignored).

    Summing every DEBIT category into one "spent" figure counts a mortgage
    payment and an investment transfer as spending. That was harmless for a
    student with rent and groceries; for an adult with a mortgage, an offset
    account and a share portfolio it is the most visible way to be wrong.
    See ``api_contracts.categories`` and ADR 020.
    """
    totals = dict.fromkeys(SpendClass, Decimal("0"))
    for row in rows:
        category, net_spend = row[0], row[1]
        totals[spend_class(category)] += Decimal(str(net_spend))
    return totals


def _pace(spent: Decimal, budget: Decimal | None) -> tuple[str, Decimal | None]:
    """Simple deterministic pace flag: over / near (>90%) / ok.

    (The PCHIP pace projection can replace this later; the flag must stay
    derivable from numbers already in the block.)
    """
    if budget is None or budget <= 0:
        return "", None
    if spent > budget:
        return "over", spent - budget
    if spent > budget * Decimal("0.9"):
        return "near", None
    return "ok", None


def _sub_creep_note(price_history: Any, current: Any) -> str:
    """Best-effort 'old to new' note from subscriptions.price_history."""
    try:
        amounts = [entry["amount"] for entry in price_history if "amount" in entry]
        if amounts:
            return f"{_money(amounts[0])} to {_money(current)}"
    except (TypeError, KeyError):
        pass
    return f"now {_money(current)}"


def assemble_state_block(
    *,
    now: datetime,
    sts_cache: dict[str, Any],
    profile: tuple[str | None, str | None, date | None] | None,
    month_rows: list[tuple[str, Decimal, int]],
    budgets: dict[str, Decimal],
    trend_rows: list[tuple[str, str, Decimal]],
    bills: list[tuple[str, Decimal, date]],
    price_changed_subs: list[tuple[str, Decimal, Any]],
    goals: list[tuple[str, Decimal, Decimal, date | None]],
    top_insight: tuple[Any, str, str | None, dict[str, Any]] | None = None,
) -> dict[str, Any]:
    """Pure assembly of the State Block dict from pre-fetched rows.

    Compact keys, no prose, every amount an exact 2-dp string
    (JEFF_OVERHAUL §5). Deterministic given its inputs — unit-tested
    without a database.
    """
    this_month = _month_id(now.date())

    block: dict[str, Any] = {"as_of": now.isoformat()}

    u: dict[str, Any] = {}
    if profile is not None:
        name, tone, next_pay = profile
        if name:
            u["name"] = name
        if tone:
            u["tone"] = tone
        if next_pay:
            u["next_pay"] = next_pay.isoformat()
    if u:
        block["u"] = u

    block["sts"] = {
        "today": _money(sts_cache["sts"]),
        "days_left": sts_cache.get("days_remaining"),
    }

    cat: dict[str, Any] = {}
    totals = split_outflow(month_rows)
    for category, net_spend, txn_count in month_rows:
        spent = Decimal(str(net_spend))
        entry: dict[str, Any] = {"s": _money(spent), "n": txn_count}
        budget = budgets.get(category)
        if budget is not None:
            entry["b"] = _money(budget)
        pace, over_by = _pace(spent, budget)
        if pace:
            entry["pace"] = pace
        if over_by is not None:
            entry["over_by"] = _money(over_by)
        cat[category] = entry

    out_mtd = sum(totals.values(), Decimal("0"))
    # NB: not named `m` — `m` is the loop variable of the two trend
    # comprehensions below. They are comprehension-scoped today, but a future
    # edit to a plain for-loop would silently clobber this dict.
    month_block: dict[str, Any] = {
        "id": this_month,
        "out_mtd": _money(out_mtd),
        "spend_mtd": _money(totals[SpendClass.CONSUMPTION]),
        "cat": cat,
    }
    # Emitted only when non-zero — the block runs to a ~550-token budget
    # (JEFF_OVERHAUL §5) and most users will not have all four.
    for key, klass in (
        ("fixed_mtd", SpendClass.COMMITTED),
        ("wealth_mtd", SpendClass.WEALTH),
        ("xfer_mtd", SpendClass.TRANSFER),
    ):
        if totals[klass] > 0:
            month_block[key] = _money(totals[klass])
    block["m"] = month_block

    # trend3: months ascending, current month last, capped to the categories
    # with the highest current-month spend (token budget).
    top_categories = sorted(cat, key=lambda c: Decimal(cat[c]["s"]), reverse=True)
    top_categories = set(top_categories[:MAX_TREND_CATEGORIES])
    months = [_months_back(now.date(), 2), _months_back(now.date(), 1), this_month]
    trend: dict[str, list[str]] = {}
    by_month: dict[tuple[str, str], Decimal] = {(m, c): Decimal(str(v)) for m, c, v in trend_rows}
    for category in sorted(top_categories):
        series = [_money(by_month.get((m, category), Decimal("0"))) for m in months]
        if any(Decimal(v) != 0 for v in series):
            trend[category] = series
    if trend:
        block["trend3"] = trend

    flags: list[dict[str, Any]] = []
    for payee, amount, due in bills:
        flags.append({"t": "bill", "name": payee, "amt": _money(amount), "due": due.isoformat()})
    for merchant, amount, price_history in price_changed_subs:
        flags.append(
            {"t": "sub_creep", "merch": merchant, "note": _sub_creep_note(price_history, amount)}
        )
    for category, entry in cat.items():
        if entry.get("pace") == "over":
            flags.append({"t": "over", "cat": category, "amt": entry["over_by"]})
    if flags:
        block["flags"] = flags[:MAX_FLAGS]

    goal_list = [
        {
            "n": title,
            "tgt": _money(target),
            "cur": _money(saved),
            **({"eta": eta.isoformat()} if eta else {}),
        }
        for title, target, saved, eta in goals[:MAX_GOALS]
    ]
    if goal_list:
        block["goals"] = goal_list

    # Highest-scored pending card (JEFF_OVERHAUL §7.3) — lets Jeff open the
    # chat with it at zero extra latency. Compact: id + type + facts (+ copy
    # once the Phase-4 polish writes it); the novelty key stays internal.
    if top_insight is not None:
        insight_id, insight_type, copy, payload = top_insight
        facts = {key: value for key, value in payload.items() if key != "k"}
        top_entry: dict[str, Any] = {"id": str(insight_id), "t": insight_type, **facts}
        if copy:
            top_entry["copy"] = copy
        block["top_insight"] = top_entry

    # No monthly aggregates → the pipeline has nothing on this user yet.
    block["cold_start"] = not month_rows
    return block


async def build_and_persist_user_state(
    user_id: uuid.UUID,
    session_factory: async_sessionmaker[AsyncSession],
    *,
    sts_cache: dict[str, Any],
) -> dict[str, Any]:
    """Fetch the block's inputs in one GUC-scoped transaction and upsert
    ``app.user_state``.

    Demo adaptation: no ``SET LOCAL ROLE sts_rw`` (no per-service roles in the
    demo database) and no RLS, so the reads that rely on RLS for user scoping
    in production are correct here only because the demo has one user."""
    now = datetime.now(UTC)
    today = now.date()
    this_month = _month_id(today)
    from_month = _months_back(today, 2)

    async with session_factory() as session, session.begin():
        await session.execute(
            text("SELECT set_config('app.current_user_id', :uid, true)"),
            {"uid": str(user_id)},
        )

        profile_row = (
            await session.execute(
                text("SELECT display_name, tone, next_pay_date FROM app.user_profile LIMIT 1")
            )
        ).first()

        month_rows = (
            await session.execute(
                text(
                    "SELECT category, net_spend, txn_count "
                    "FROM analytics.monthly_spending WHERE month = :m"
                ),
                {"m": this_month},
            )
        ).all()

        budget_rows = (
            await session.execute(
                text("SELECT category, monthly_cap FROM sts.budget_overrides WHERE enabled = true")
            )
        ).all()

        trend_rows = (
            await session.execute(
                text(
                    "SELECT month, category, net_spend FROM analytics.monthly_spending "
                    "WHERE month >= :m_from AND month <= :m_to"
                ),
                {"m_from": from_month, "m_to": this_month},
            )
        ).all()

        bill_rows = (
            await session.execute(
                text(
                    "SELECT payee, amount, next_due_date FROM sts.bills "
                    "WHERE paid = false AND next_due_date IS NOT NULL "
                    "AND next_due_date <= :soon ORDER BY next_due_date LIMIT 5"
                ),
                {"soon": today + timedelta(days=BILL_LOOKAHEAD_DAYS)},
            )
        ).all()

        sub_rows = (
            await session.execute(
                text(
                    "SELECT merchant_name, amount, price_history "
                    "FROM analytics.subscriptions WHERE status = 'PRICE_CHANGED' LIMIT 5"
                )
            )
        ).all()

        goal_rows = (
            await session.execute(
                text(
                    "SELECT title, target_amount, saved_amount, forecast_eta "
                    "FROM goals.goals WHERE archived_at IS NULL "
                    "ORDER BY created_at LIMIT :n"
                ),
                {"n": MAX_GOALS},
            )
        ).all()

        top_insight_row = (
            await session.execute(
                text(
                    "SELECT id, type, copy, payload FROM app.jeff_insights "
                    "WHERE status = 'pending' "
                    "ORDER BY score DESC, created_at DESC LIMIT 1"
                )
            )
        ).first()

        block = assemble_state_block(
            now=now,
            sts_cache=sts_cache,
            profile=tuple(profile_row) if profile_row else None,  # type: ignore[arg-type]
            month_rows=[tuple(r) for r in month_rows],  # type: ignore[misc]
            budgets={r[0]: Decimal(str(r[1])) for r in budget_rows},
            trend_rows=[tuple(r) for r in trend_rows],  # type: ignore[misc]
            bills=[tuple(r) for r in bill_rows],  # type: ignore[misc]
            price_changed_subs=[tuple(r) for r in sub_rows],  # type: ignore[misc]
            goals=[tuple(r) for r in goal_rows],  # type: ignore[misc]
            top_insight=tuple(top_insight_row) if top_insight_row else None,  # type: ignore[arg-type]
        )

        await session.execute(
            text(
                "INSERT INTO app.user_state (user_id, state, built_at) "
                "VALUES (:uid, CAST(:state AS jsonb), now()) "
                "ON CONFLICT (user_id) DO UPDATE "
                "SET state = EXCLUDED.state, built_at = now()"
            ),
            {"uid": str(user_id), "state": json_encode(block)},
        )

    logger.info(
        "user_state_built",
        user_id=str(user_id),
        cold_start=block["cold_start"],
        categories=len(block["m"]["cat"]),
        flags=len(block.get("flags", [])),
    )
    return block
