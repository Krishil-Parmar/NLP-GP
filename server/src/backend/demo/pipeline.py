"""The demo's stand-in for Velm's worker pipeline.

In Velm, three services keep Jeff's inputs current after every bank refresh:
the categorizer rebuilds ``analytics.monthly_spending``, the sts-engine
computes safe-to-spend, generates insight cards and builds the State Block.
None of those services exist here, so :func:`rebuild_derived` does the same
jobs, in the same order, over the demo user's ``app.transactions``:

  1. roll recurring dates forward (bills, payday) so a seed made last week
     still talks about the next payday, not one in the past
  2. recompute ``analytics.monthly_spending``, same SQL as the categorizer
  3. compute safe-to-spend into ``app.sts_outputs`` (a simplified,
     deterministic cycle budget; Velm's Bayesian engine is out of scope)
  4. generate insight cards with the sts-engine's own ``generate_candidates``
  5. build the State Block with the sts-engine's own ``assemble_state_block``

It runs at the end of the seed, and again whenever Jeff calls ``refresh_data``.
"""

from __future__ import annotations

import uuid
from datetime import UTC, date, datetime, timedelta
from decimal import Decimal
from typing import Any

import structlog
from api_contracts.categories import SpendClass, categories_in
from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from backend.demo.insights import BILL_LOOKAHEAD_DAYS, generate_candidates
from backend.demo.serialization import json_encode
from backend.demo.state_build import _money, _month_id, _months_back, build_and_persist_user_state
from backend.repository.scoped_session import scoped_session

logger = structlog.get_logger(__name__)

# Dismissed or acted cards stay away this long, like the sts-engine's novelty decay.
NOVELTY_DAYS = 14
# The chat screen shows a strip of cards; more than this is noise in a demo.
MAX_PENDING_INSIGHTS = 4
# Kept back from each pay when computing safe-to-spend.
STS_BUFFER_SHARE = Decimal("0.05")
_DAYS_PER_MONTH = Decimal("30.44")


async def rebuild_derived(
    session_factory: async_sessionmaker[AsyncSession],
    user_id: uuid.UUID,
    *,
    today: date | None = None,
) -> dict[str, Any]:
    """Recompute everything Jeff reads that is derived from transactions.
    Returns the new State Block."""
    today = today or datetime.now(UTC).date()

    async with scoped_session(session_factory, user_id=user_id) as session:
        await _roll_recurring_dates_forward(session, user_id, today)
        await _refresh_monthly_spending(session, user_id)
        sts, days_left = await _compute_safe_to_spend(session, user_id, today)
        await _refresh_insights(session, user_id, today)

    block = await build_and_persist_user_state(
        user_id, session_factory, sts_cache={"sts": sts, "days_remaining": days_left}
    )
    logger.info("demo_pipeline_rebuilt", sts=_money(sts), days_left=days_left)
    return block


async def _roll_recurring_dates_forward(
    session: AsyncSession, user_id: uuid.UUID, today: date
) -> None:
    """Move every past due date to its next occurrence on or after today
    (payday: strictly after, because today's pay has already landed)."""
    await session.execute(
        text(
            "UPDATE sts.bills SET paid = false, next_due_date = next_due_date + "
            "  (CEIL((CAST(:today AS date) - next_due_date)::numeric / recurrence_days) * recurrence_days)::int "
            "WHERE user_id = :uid AND next_due_date < :today"
        ),
        {"uid": user_id, "today": today},
    )
    await session.execute(
        text(
            "UPDATE sts.income_streams SET next_pay_date = next_pay_date + "
            "  ((FLOOR((CAST(:today AS date) - next_pay_date)::numeric / interval_median) + 1)"
            "   * interval_median)::int "
            "WHERE user_id = :uid AND next_pay_date <= :today"
        ),
        {"uid": user_id, "today": today},
    )
    await session.execute(
        text(
            "UPDATE app.user_profile p SET next_pay_date = s.next_pay_date "
            "FROM sts.income_streams s "
            "WHERE p.user_id = :uid AND s.user_id = :uid AND s.is_primary"
        ),
        {"uid": user_id},
    )


async def _refresh_monthly_spending(session: AsyncSession, user_id: uuid.UUID) -> None:
    """Full recompute, the same SQL as the categorizer's
    ``AuroraRepository.refresh_monthly_spending``: DEBIT only, absolute
    amounts, grouped by (month, category name), net = gross."""
    await session.execute(
        text("DELETE FROM analytics.monthly_spending WHERE user_id = :uid"), {"uid": user_id}
    )
    await session.execute(
        text(
            """
            INSERT INTO analytics.monthly_spending
                (user_id, month, category, txn_count, gross_spend, net_spend)
            SELECT t.user_id,
                   to_char(t.transaction_date, 'YYYY-MM'),
                   COALESCE(c.name, 'Uncategorized'),
                   count(*),
                   round(sum(abs(t.amount))::numeric, 2),
                   round(sum(abs(t.amount))::numeric, 2)
            FROM app.transactions t
            LEFT JOIN app.categories c ON c.id = t.category_id
            WHERE t.user_id = :uid AND t.base_type = 'DEBIT'
            GROUP BY 1, 2, 3
            """
        ),
        {"uid": user_id},
    )


async def _compute_safe_to_spend(
    session: AsyncSession, user_id: uuid.UUID, today: date
) -> tuple[Decimal, int]:
    """What is left of this pay after the cycle's share of fixed commitments
    and what has already been consumed since payday.

        pay
        - (monthly bills + monthly wealth transfers) x cycle_days / 30.44
        - consumption spent since the last payday
        - a 5% buffer

    Velm's sts-engine runs a Bayesian per-category forecast; this is the
    deterministic skeleton of the same idea, which is all a demo needs for the
    figure to be coherent with the transactions Jeff can see.
    """
    pay_row = (
        await session.execute(
            text(
                "SELECT avg_amount, interval_median, next_pay_date FROM sts.income_streams "
                "WHERE user_id = :uid AND is_primary LIMIT 1"
            ),
            {"uid": user_id},
        )
    ).first()
    if pay_row is None:
        raise RuntimeError("demo data has no primary income stream; run the seed")
    pay, cycle_days, next_pay = Decimal(str(pay_row[0])), int(pay_row[1]), pay_row[2]
    last_pay = next_pay - timedelta(days=cycle_days)
    days_left = max(1, (next_pay - today).days)

    monthly_bills = (
        await session.execute(
            text(
                "SELECT COALESCE(SUM(amount * 30.44 / GREATEST(recurrence_days, 1)), 0) "
                "FROM sts.bills WHERE user_id = :uid AND confidence >= 0.80"
            ),
            {"uid": user_id},
        )
    ).scalar_one()

    wealth = sorted(categories_in(SpendClass.WEALTH))
    three_months_ago = _months_back(today, 3)
    last_month = _months_back(today, 1)
    wealth_3m = (
        await session.execute(
            text(
                "SELECT COALESCE(SUM(net_spend), 0) FROM analytics.monthly_spending "
                "WHERE user_id = :uid AND month BETWEEN :m_from AND :m_to "
                "AND category = ANY(:cats)"
            ),
            {"uid": user_id, "m_from": three_months_ago, "m_to": last_month, "cats": wealth},
        )
    ).scalar_one()
    monthly_wealth = Decimal(str(wealth_3m)) / 3

    consumption = sorted(categories_in(SpendClass.CONSUMPTION))
    spent_this_cycle = (
        await session.execute(
            text(
                "SELECT COALESCE(SUM(-t.amount), 0) FROM app.transactions t "
                "JOIN app.categories c ON c.id = t.category_id "
                "WHERE t.user_id = :uid AND t.amount < 0 AND NOT t.is_hidden "
                "AND t.transaction_date >= :since AND t.transaction_date <= :today "
                "AND c.name = ANY(:cats)"
            ),
            {"uid": user_id, "since": last_pay, "today": today, "cats": consumption},
        )
    ).scalar_one()

    fixed_share = (Decimal(str(monthly_bills)) + monthly_wealth) * cycle_days / _DAYS_PER_MONTH
    deterministic = pay - fixed_share - Decimal(str(spent_this_cycle))
    buffer = pay * STS_BUFFER_SHARE
    sts = max(Decimal("0"), deterministic - buffer).quantize(Decimal("0.01"))

    await session.execute(
        text("DELETE FROM app.sts_outputs WHERE user_id = :uid"), {"uid": user_id}
    )
    await session.execute(
        text(
            "INSERT INTO app.sts_outputs "
            "(user_id, safe_to_spend, deterministic_layer, bayesian_layer, explanation) "
            "VALUES (:uid, :sts, :det, :bay, CAST(:expl AS jsonb))"
        ),
        {
            "uid": user_id,
            "sts": sts,
            "det": deterministic.quantize(Decimal("0.01")),
            "bay": sts,
            "expl": json_encode(
                {
                    "model": "demo-deterministic",
                    "pay": _money(pay),
                    "cycle": {"from": last_pay, "next_pay": next_pay, "days_left": days_left},
                    "fixed_share": _money(fixed_share),
                    "spent_this_cycle": _money(spent_this_cycle),
                    "buffer": _money(buffer),
                }
            ),
        },
    )
    return sts, days_left


async def _refresh_insights(session: AsyncSession, user_id: uuid.UUID, today: date) -> None:
    """Pending cards are regenerated from scratch; cards the user dismissed or
    acted on in the last fortnight are not offered again."""
    this_month = _month_id(today)
    params = {"uid": user_id}

    month_rows = (
        await session.execute(
            text(
                "SELECT category, net_spend FROM analytics.monthly_spending "
                "WHERE user_id = :uid AND month = :m"
            ),
            {**params, "m": this_month},
        )
    ).all()
    budgets = {
        row[0]: Decimal(str(row[1]))
        for row in (
            await session.execute(
                text(
                    "SELECT category, monthly_cap FROM sts.budget_overrides "
                    "WHERE user_id = :uid AND enabled"
                ),
                params,
            )
        ).all()
    }
    prior_rows = (
        await session.execute(
            text(
                "SELECT month, category, net_spend FROM analytics.monthly_spending "
                "WHERE user_id = :uid AND month >= :m_from AND month < :m_to"
            ),
            {**params, "m_from": _months_back(today, 2), "m_to": this_month},
        )
    ).all()
    bills = (
        await session.execute(
            text(
                "SELECT payee, amount, next_due_date FROM sts.bills "
                "WHERE user_id = :uid AND NOT paid AND next_due_date IS NOT NULL "
                "AND next_due_date <= :soon ORDER BY next_due_date LIMIT 5"
            ),
            {**params, "soon": today + timedelta(days=BILL_LOOKAHEAD_DAYS)},
        )
    ).all()
    subs = (
        await session.execute(
            text(
                "SELECT merchant_name, amount, price_history, cadence_days "
                "FROM analytics.subscriptions WHERE user_id = :uid AND status = 'PRICE_CHANGED'"
            ),
            params,
        )
    ).all()

    candidates = generate_candidates(
        today=today,
        month_rows=[(r[0], Decimal(str(r[1]))) for r in month_rows],
        budgets=budgets,
        prior_rows=[(r[0], r[1], Decimal(str(r[2]))) for r in prior_rows],
        bills=[(r[0], Decimal(str(r[1])), r[2]) for r in bills],
        price_changed_subs=[(r[0], Decimal(str(r[1])), r[2], float(r[3])) for r in subs],
        dup_pairs=[],
    )

    await session.execute(
        text("DELETE FROM app.jeff_insights WHERE user_id = :uid AND status = 'pending'"), params
    )
    recently_closed = {
        (row[0], row[1])
        for row in (
            await session.execute(
                text(
                    "SELECT type, payload->>'k' FROM app.jeff_insights "
                    "WHERE user_id = :uid AND created_at >= :since"
                ),
                {**params, "since": datetime.now(UTC) - timedelta(days=NOVELTY_DAYS)},
            )
        ).all()
    }
    fresh = [c for c in candidates if (c["type"], c["payload"]["k"]) not in recently_closed]
    fresh.sort(key=lambda c: c["score"], reverse=True)
    for candidate in fresh[:MAX_PENDING_INSIGHTS]:
        await session.execute(
            text(
                "INSERT INTO app.jeff_insights (user_id, type, payload, score) "
                "VALUES (:uid, :type, CAST(:payload AS jsonb), :score)"
            ),
            {
                **params,
                "type": candidate["type"],
                "payload": json_encode(candidate["payload"]),
                "score": min(candidate["score"], 0.99),
            },
        )
