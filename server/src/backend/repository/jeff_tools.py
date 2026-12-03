"""Jeff's tool belt — read-only SQL over the user's own data.

Twelve tools, each a parameterized query on an RLS-scoped session. Compact JSON
results, abbreviated keys, hard row limits, exact 2-dp money strings (the
numeric-fidelity contract shared with the State Block).

The executor never raises to the caller: invalid input or an unexpected failure
comes back as ``({"error": ...}, True)`` so the adapter can hand the model a
``toolResult`` with ``status: error`` and Jeff can say which detail he couldn't
fetch (grounding rules).

## Where the session comes from

Two shapes, deliberately. The buffered ``/api/v1/ai/chat`` route passes the
request transaction, so tools ride it like every other handler. The streaming
route (ADR 021) cannot — a turn runs for a minute and pinning a connection and
a snapshot open that long is what JEFF_OVERHAUL §6.7 warned about — so it opens
one short ``scoped_session`` per call instead. Either way the session carries
``SET LOCAL ROLE`` and the ``app.current_user_id`` GUC, so RLS is in force.

## The four things stopping this from leaking

1. **The role.** In production these run as ``jeff_ro`` (ADR 021), which holds
   SELECT and nothing else on every financial table. A tool written carelessly,
   or a prompt injection that reaches SQL somehow, still cannot write.
2. **RLS.** No query below filters by ``user_id`` by hand; the policy does it.
   That is the ADR 005 contract, and it means a forgotten filter returns
   nothing rather than somebody else's transactions.
3. **:data:`JEFF_READABLE_TABLES`.** The enumerated answer to "which tables can
   the AI reach", asserted against the ``jeff_ro`` grants so the two cannot
   drift, and against the statements built here so a new tool that reaches
   somewhere new fails the suite.
4. **:data:`FORBIDDEN_COLUMNS`.** No tool selects ``*``. Identifiers —
   ``bank_account_id``, ``provider_tx_id``, ``dedup_hash`` — are never in a
   result, so they can never be in a prompt.

## What these tools deliberately do NOT do

They do not compute. ``simulate_spend`` does the what-if arithmetic and the
model quotes it; ``project_cashflow`` projects in Python and the model reads
the numbers out. That split is what keeps numeric fidelity testable now that
answers can run to several hundred words — a model doing mental arithmetic
across twelve months of data produces figures no test can attribute to a
source.
"""

from __future__ import annotations

import json
import re
import time
import uuid
from collections.abc import Awaitable, Callable
from datetime import UTC, date, datetime, timedelta
from decimal import Decimal, InvalidOperation
from typing import Any

import structlog
from api_contracts.categories import SpendClass, spend_class
from db_schema.models.analytics import MonthlySpending, Subscription
from db_schema.models.app import Category, StsOutput, Transaction, UserProfile, UserState
from db_schema.models.goals import Goal
from db_schema.models.sts import Bill, BudgetOverride, IncomeStream
from sqlalchemy import bindparam, func, select
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.dialects.postgresql import insert as pg_insert
from sqlalchemy.ext.asyncio import AsyncSession

from backend.repository import cashflow as cashflow_repo

logger = structlog.get_logger(__name__)

# ---------------------------------------------------------------------------
# The enumerated read surface (ADR 021).
#
# This is the machine-checkable answer to "which tables is the AI accessing".
# `packages/db-schema/tests/test_jeff_role.py` proves `jeff_ro` can read
# exactly these and nothing else; `tests/test_jeff_tool_surface.py` proves the
# statements built in this module touch exactly these and nothing else. A tool
# that reaches somewhere new fails the suite rather than working locally (where
# tests connect as a superuser) and being denied in production.
#
# Every entry is user-scoped and FORCE-RLS'd except `app.categories`, which is
# the global taxonomy — category names and their SpendClass, no user data in it
# at all, and Jeff cannot name a category without it.
# ---------------------------------------------------------------------------
JEFF_READABLE_TABLES: frozenset[str] = frozenset(
    {
        "app.transactions",
        # The rollups in `repository/cashflow.py` are split-aware: they LEFT
        # JOIN this and take the leg's amount where a transaction was split.
        # Granted by migration 0022, after three analyst tools spent a release
        # failing with "permission denied" on the streaming function.
        "app.transaction_splits",
        "app.categories",
        "app.sts_outputs",
        "app.user_state",
        "app.user_profile",
        "analytics.monthly_spending",
        "analytics.subscriptions",
        "analytics.income_streams",
        "analytics.user_insights",
        "sts.budget_overrides",
        "sts.bills",
        "sts.income_streams",
        "goals.goals",
    }
)

# Columns that must never appear in a tool result, and therefore never in a
# prompt. Not secrets exactly — an account identifier is not a credential — but
# an LLM has no use for any of them and every one of them is the kind of string
# that ends up quoted back verbatim in an answer about a transaction.
#
# The rule this enforces is simply "no tool selects *": each query below names
# its output columns, and a test walks the compiled SQL for these names.
FORBIDDEN_COLUMNS: frozenset[str] = frozenset(
    {
        "bank_account_id",
        "provider_tx_id",
        "source_consent_id",
        "dedup_hash",
        "supabase_user_id",
        "token_encrypted",
    }
)

_MONTH_RE = re.compile(r"^\d{4}-(0[1-9]|1[0-2])$")
MAX_ROWS = 20
MAX_TREND_MONTHS = 12
# Same ceiling the /api/v1/cashflow route enforces. A window is a scan over the
# (user_id, transaction_date) index, and past a year the model is asking a
# question a chart answers better than a paragraph.
MAX_WINDOW_DAYS = 366
MAX_FACTS = 20
FRESH_WITHIN = timedelta(hours=2)
# In-process re-enqueue throttle (per user): a refresh takes minutes to land,
# during which built_at stays old — don't let repeat asks stack jobs. Lambda
# PC=1 makes a container-local dict a decent v1 guard.
_REFRESH_THROTTLE_SECONDS = 600.0
_last_refresh_at: dict[str, float] = {}

# The route injects this: finds the active consent + publishes the refresh
# job, returns the job id (or raises ToolInputError with a user-safe reason).
RefreshHook = Callable[[], Awaitable[str]]


def _money(value: Any) -> str:
    return str(Decimal(str(value)).quantize(Decimal("0.01")))


def _month_bounds(month: str) -> tuple[date, date]:
    """[first day of month, first day of next month)."""
    year, mon = int(month[:4]), int(month[5:7])
    start = date(year, mon, 1)
    end = date(year + 1, 1, 1) if mon == 12 else date(year, mon + 1, 1)
    return start, end


def _months_back(day: date, n: int) -> str:
    year, month = day.year, day.month - n
    while month < 1:
        month += 12
        year -= 1
    return f"{year:04d}-{month:02d}"


class JeffToolExecutor:
    """Executes Jeff's tools against the request's session. Read-only except
    ``save_fact`` (consent-confirmed profile facts) — writes ride the request
    transaction like every other handler write."""

    def __init__(
        self,
        session: AsyncSession,
        *,
        user_id: uuid.UUID | None = None,
        refresh_hook: RefreshHook | None = None,
    ) -> None:
        self._session = session
        self._user_id = user_id
        self._refresh_hook = refresh_hook

    async def execute(self, name: str, args: dict[str, Any]) -> tuple[dict[str, Any], bool]:
        handler = getattr(self, f"_{name}", None)
        if handler is None:
            return {"error": f"unknown tool: {name}"}, True
        try:
            return await handler(args), False
        except ToolRefusedError as exc:
            return {"error": str(exc)}, True
        except Exception as exc:  # pragma: no cover - defensive
            logger.warning("jeff_tool_failed", tool=name, exc_type=type(exc).__name__)
            return {"error": "lookup failed"}, True

    # --- tools ----------------------------------------------------------------

    async def _get_month(self, args: dict[str, Any]) -> dict[str, Any]:
        month = _require_month(args)
        rows = (
            await self._session.execute(
                select(
                    MonthlySpending.category, MonthlySpending.net_spend, MonthlySpending.txn_count
                ).where(MonthlySpending.month == month)
            )
        ).all()
        budget_rows = (
            (
                await self._session.execute(
                    select(BudgetOverride.category, BudgetOverride.monthly_cap).where(
                        BudgetOverride.enabled.is_(True)
                    )
                )
            )
            .tuples()
            .all()
        )
        budgets: dict[str, Decimal] = dict(budget_rows)
        cat = {
            category: {
                "s": _money(net_spend),
                "n": txn_count,
                **({"b": _money(budgets[category])} if category in budgets else {}),
            }
            for category, net_spend, txn_count in rows
        }
        result: dict[str, Any] = {"month": month, "cat": cat}
        if not cat:
            result["note"] = "no data for this month"
        return result

    async def _get_transactions(self, args: dict[str, Any]) -> dict[str, Any]:
        month = _require_month(args)
        start, end = _month_bounds(month)
        limit = min(int(args.get("limit") or MAX_ROWS), MAX_ROWS)

        stmt = (
            select(
                Transaction.transaction_date,
                Transaction.amount,
                Transaction.merchant_name,
                Transaction.clean_description,
                Transaction.description,
                Category.name,
            )
            .join(Category, Transaction.category_id == Category.id, isouter=True)
            .where(
                Transaction.transaction_date >= start,
                Transaction.transaction_date < end,
                Transaction.amount < 0,  # spending only; amounts returned positive
            )
        )
        if args.get("category"):
            stmt = stmt.where(Category.name == str(args["category"]).upper())
        if args.get("merchant"):
            merchant = str(args["merchant"]).strip()
            stmt = stmt.where(Transaction.merchant_name.ilike(f"%{merchant}%"))
        if args.get("min_amount") is not None:
            floor = Decimal(str(args["min_amount"]))
            stmt = stmt.where(Transaction.amount <= -floor)
        stmt = stmt.order_by(Transaction.transaction_date.desc()).limit(limit)

        rows = (await self._session.execute(stmt)).all()
        txns = [
            {
                "d": txn_date.isoformat(),
                "amt": _money(-amount),
                "merch": merchant or clean_desc or desc or "unknown",
                **({"cat": cat_name} if cat_name else {}),
            }
            for txn_date, amount, merchant, clean_desc, desc, cat_name in rows
        ]
        result: dict[str, Any] = {"month": month, "txns": txns}
        if len(txns) == limit:
            result["note"] = f"capped at {limit} rows"
        if not txns:
            result["note"] = "no matching transactions"
        return result

    async def _get_trend(self, args: dict[str, Any]) -> dict[str, Any]:
        scope = str(args.get("scope") or "").strip()
        if not scope:
            raise _ToolInputError("scope is required: a category name or 'overall'")
        months = min(int(args.get("months") or 6), MAX_TREND_MONTHS)
        from_month = _months_back(datetime.now(UTC).date(), months - 1)

        stmt = (
            select(MonthlySpending.month, func.sum(MonthlySpending.net_spend))
            .where(MonthlySpending.month >= from_month)
            .group_by(MonthlySpending.month)
            .order_by(MonthlySpending.month)
        )
        if scope.lower() != "overall":
            stmt = stmt.where(MonthlySpending.category == scope.upper())

        rows = (await self._session.execute(stmt)).all()
        series = {month: _money(total) for month, total in rows}
        result: dict[str, Any] = {"scope": scope, "series": series}
        if not series:
            result["note"] = "no data in this window"
        return result

    async def _simulate_spend(self, args: dict[str, Any]) -> dict[str, Any]:
        try:
            amount = Decimal(str(args.get("amount"))).quantize(Decimal("0.01"))
        except (InvalidOperation, TypeError) as exc:
            raise _ToolInputError("amount must be a number of dollars") from exc
        if amount <= 0:
            raise _ToolInputError("amount must be positive")

        sts_before = (
            await self._session.execute(
                select(StsOutput.safe_to_spend).order_by(StsOutput.computed_at.desc()).limit(1)
            )
        ).scalar_one_or_none()
        if sts_before is None:
            raise _ToolInputError("no safe-to-spend computed yet (no bank data)")

        result: dict[str, Any] = {
            "amount": _money(amount),
            "sts_before": _money(sts_before),
            "sts_after": _money(Decimal(str(sts_before)) - amount),
        }

        category = str(args.get("category") or "").upper().strip()
        if category:
            today = datetime.now(UTC).date()
            this_month = f"{today.year:04d}-{today.month:02d}"
            spent = (
                await self._session.execute(
                    select(MonthlySpending.net_spend).where(
                        MonthlySpending.month == this_month,
                        MonthlySpending.category == category,
                    )
                )
            ).scalar_one_or_none() or Decimal("0")
            budget = (
                await self._session.execute(
                    select(BudgetOverride.monthly_cap).where(
                        BudgetOverride.category == category,
                        BudgetOverride.enabled.is_(True),
                    )
                )
            ).scalar_one_or_none()
            new_spent = Decimal(str(spent)) + amount
            cat_result: dict[str, Any] = {"name": category, "spent_after": _money(new_spent)}
            if budget is not None:
                cat_result["b"] = _money(budget)
                if new_spent > Decimal(str(budget)):
                    cat_result["would_be_over"] = True
                    cat_result["over_by"] = _money(new_spent - Decimal(str(budget)))
                else:
                    cat_result["would_be_over"] = False
            result["cat"] = cat_result
        return result


    # --- the analyst tools (ADR 021) -----------------------------------------
    #
    # These exist because `repository/cashflow.py` already computes the
    # reconciled decomposition — income - committed - consumption - wealth -
    # fees = net, split-aware, with TRANSFER on neither side — and until now
    # Jeff could not see any of it. They REUSE those functions rather than
    # re-deriving the taxonomy: a fourth copy of the classification is exactly
    # the bug the Money Map work existed to remove.

    async def _get_cashflow(self, args: dict[str, Any]) -> dict[str, Any]:
        """Where the money actually went over an arbitrary window.

        The multi-dimensional workhorse. "How did Q2 go", "what did the last
        six months look like", "am I actually saving" — all one query, and all
        answered with the same buckets the Money Map screen draws, so Jeff and
        the charts can never disagree about the same period.
        """
        start, end = _require_window(args)
        rows = await cashflow_repo.category_rollup(self._session, start=start, end=end)
        count = await cashflow_repo.transaction_count(self._session, start=start, end=end)
        summary = cashflow_repo.decompose(rows, transaction_count=count)

        by_category = {
            row.category or "UNCATEGORIZED": _money(row.amount)
            for row in sorted(
                (r for r in rows if not r.is_credit),
                key=lambda r: r.amount,
                reverse=True,
            )[:MAX_ROWS]
        }
        result: dict[str, Any] = {
            "from": start.isoformat(),
            "to": (end - timedelta(days=1)).isoformat(),
            "income": _money(summary.income),
            "committed": _money(summary.committed),
            "consumption": _money(summary.consumption),
            "wealth": _money(summary.wealth),
            "fees": _money(summary.fees),
            "net": _money(summary.net),
            "n": summary.transaction_count,
            "cat": by_category,
            # Spelled out so the model never has to work out which buckets add
            # up, and never invents a total by adding the wrong ones.
            "note": (
                "income - committed - consumption - wealth - fees = net. "
                "Transfers between the user's own accounts are in NEITHER side."
            ),
        }
        if summary.savings_rate is not None:
            result["savings_rate"] = str(summary.savings_rate)
        if not rows:
            result["note"] = "no transactions in this window"
        return result

    async def _compare_periods(self, args: dict[str, Any]) -> dict[str, Any]:
        """Two windows side by side, with the deltas already computed.

        "Am I better off than last year" is a question about a difference, and
        a model asked to subtract twelve pairs of numbers will eventually get
        one wrong. The subtraction happens here.
        """
        a_start, a_end = _require_window(args, prefix="a_")
        b_start, b_end = _require_window(args, prefix="b_")

        async def summarise(start: date, end: date):
            rows = await cashflow_repo.category_rollup(self._session, start=start, end=end)
            count = await cashflow_repo.transaction_count(self._session, start=start, end=end)
            return cashflow_repo.decompose(rows, transaction_count=count)

        first, second = await summarise(a_start, a_end), await summarise(b_start, b_end)
        fields = ("income", "committed", "consumption", "wealth", "fees", "net")
        return {
            "a": {"from": a_start.isoformat(), **{f: _money(getattr(first, f)) for f in fields}},
            "b": {"from": b_start.isoformat(), **{f: _money(getattr(second, f)) for f in fields}},
            "change": {f: _money(getattr(second, f) - getattr(first, f)) for f in fields},
            "note": "change is b minus a; positive means b was larger.",
        }

    async def _get_recurring(self, args: dict[str, Any]) -> dict[str, Any]:
        """What the user is locked into every month.

        Two sources because they detect different things and neither subsumes
        the other: `analytics.subscriptions` finds merchant-shaped recurrence
        (a streaming service), `sts.bills` finds obligation-shaped recurrence
        (rent, insurance, a loan repayment). Answering "what are my
        commitments" from one of them alone gets half the answer.
        """
        subs = (
            await self._session.execute(
                select(
                    Subscription.merchant_name,
                    Subscription.amount,
                    Subscription.cadence,
                    Subscription.status,
                    Subscription.next_expected_date,
                )
                .where(Subscription.status != "CANCELLED")
                .order_by(Subscription.amount.desc())
                .limit(MAX_ROWS)
            )
        ).all()
        bills = (
            await self._session.execute(
                select(
                    Bill.payee,
                    Bill.category,
                    Bill.amount,
                    Bill.recurrence_days,
                    Bill.next_due_date,
                    Bill.paid,
                )
                # Below 0.80 the STS engine itself does not treat a bill as
                # confirmed, and a speculative commitment is worse than a
                # missing one when the user is planning around it.
                .where(Bill.confidence >= Decimal("0.80"))
                .order_by(Bill.amount.desc())
                .limit(MAX_ROWS)
            )
        ).all()

        result: dict[str, Any] = {
            "subs": [
                {
                    "merch": name,
                    "amt": _money(amount),
                    "every": cadence,
                    **({"status": status} if status != "ACTIVE" else {}),
                    **({"next": next_date.isoformat()} if next_date else {}),
                }
                for name, amount, cadence, status, next_date in subs
            ],
            "bills": [
                {
                    "payee": payee,
                    "cat": category,
                    "amt": _money(amount),
                    "every_days": days,
                    "paid_this_cycle": paid,
                    **({"due": due.isoformat()} if due else {}),
                }
                for payee, category, amount, days, due, paid in bills
            ],
        }
        if not result["subs"] and not result["bills"]:
            result["note"] = "nothing recurring detected yet"
        return result

    async def _project_cashflow(self, args: dict[str, Any]) -> dict[str, Any]:
        """Forward projection from detected income and confirmed bills.

        Computed here, in Python, never by the model. The whole point of the
        numeric-fidelity rule is that every figure Jeff says traces to a
        source; a model multiplying a fortnightly salary across seven months in
        its head produces numbers no test can attribute to anything.

        Deliberately simple, and honest about it: detected income minus
        confirmed bills minus the user's own recent consumption run-rate. It is
        a run-rate, not a forecast — it assumes next month looks like the last
        three, which is exactly the assumption a person makes when they do this
        on paper, and the `basis` field says so out loud so Jeff can too.
        """
        months = min(max(int(args.get("months") or 3), 1), 12)
        today = datetime.now(UTC).date()

        income_rows = (
            await self._session.execute(
                select(IncomeStream.avg_amount, IncomeStream.interval_median)
            )
        ).all()
        monthly_income = sum(
            (Decimal(str(amount)) * Decimal("30.44") / Decimal(str(max(interval, 1)))
             for amount, interval in income_rows),
            Decimal("0"),
        )

        bill_rows = (
            await self._session.execute(
                select(Bill.amount, Bill.recurrence_days).where(Bill.confidence >= Decimal("0.80"))
            )
        ).all()
        monthly_bills = sum(
            (Decimal(str(amount)) * Decimal("30.44") / Decimal(str(max(days, 1)))
             for amount, days in bill_rows),
            Decimal("0"),
        )

        # Consumption run-rate from the last three complete-ish months, using
        # the same split-aware, class-aware rollup every other surface uses.
        window_start = cashflow_repo.add_months(today, -3)
        rows = await cashflow_repo.category_rollup(
            self._session, start=window_start, end=today
        )
        consumption = sum(
            (r.amount for r in rows
             if not r.is_credit and spend_class(r.category) is SpendClass.CONSUMPTION),
            Decimal("0"),
        )
        elapsed_days = max((today - window_start).days, 1)
        monthly_consumption = consumption * Decimal("30.44") / Decimal(elapsed_days)

        monthly_net = monthly_income - monthly_bills - monthly_consumption
        result: dict[str, Any] = {
            "months": months,
            "monthly_income": _money(monthly_income),
            "monthly_bills": _money(monthly_bills),
            "monthly_consumption": _money(monthly_consumption),
            "monthly_net": _money(monthly_net),
            "projected_net": _money(monthly_net * months),
            "basis": (
                "Detected income and confirmed bills, annualised to a month, "
                f"minus the consumption run-rate over the {elapsed_days} days "
                "to today. A run-rate, not a forecast: it assumes the coming "
                "months look like the recent ones. Say so when you use it."
            ),
        }
        if not income_rows:
            result["note"] = "no income stream detected yet — the projection is spending only"
        return result

    async def _simulate_plan(self, args: dict[str, Any]) -> dict[str, Any]:
        """A repeating commitment over N months. The multi-month `simulate_spend`.

        "What if I put an extra $500 a month at the mortgage for two years" —
        the arithmetic is trivial and that is exactly why the model must not do
        it: a trivial slip is invisible, and it will be stated in dollars with
        total confidence.
        """
        try:
            monthly = Decimal(str(args.get("monthly_amount"))).quantize(Decimal("0.01"))
        except (InvalidOperation, TypeError) as exc:
            raise _ToolInputError("monthly_amount must be a number of dollars") from exc
        if monthly <= 0:
            raise _ToolInputError("monthly_amount must be positive")
        months = min(max(int(args.get("months") or 12), 1), 360)

        projection = await self._project_cashflow({"months": months})
        current_net = Decimal(projection["monthly_net"])
        after = current_net - monthly

        return {
            "monthly_amount": _money(monthly),
            "months": months,
            "total_committed": _money(monthly * months),
            "monthly_net_before": _money(current_net),
            "monthly_net_after": _money(after),
            "affordable": after >= 0,
            **({"short_by": _money(-after)} if after < 0 else {}),
            "basis": projection["basis"],
        }

    async def _get_goals(self, args: dict[str, Any]) -> dict[str, Any]:
        """Progress on the user's own savings goals.

        Their targets, not ours. A goal is the one place the user has already
        said what they are trying to do with their money, which makes it the
        safest thing for Jeff to steer toward — pointing at a target someone
        set for themselves is not a recommendation.
        """
        rows = (
            await self._session.execute(
                select(Goal.title, Goal.target_amount, Goal.saved_amount, Goal.target_date)
                .order_by(Goal.created_at)
                .limit(MAX_ROWS)
            )
        ).all()
        goals = [
            {
                "title": title,
                "saved": _money(saved),
                "target": _money(target),
                # Computed here so the model never has to. A percentage is the
                # one derivation the grounding rules stretch to allow, and the
                # stretch is unnecessary when the tool can just say it.
                **(
                    {
                        "pct": str(
                            (Decimal(str(saved)) / Decimal(str(target)) * 100).quantize(
                                Decimal("0.1")
                            )
                        )
                    }
                    if Decimal(str(target)) > 0
                    else {}
                ),
                **({"by": target_date.isoformat()} if target_date else {}),
            }
            for title, target, saved, target_date in rows
        ]
        return {"goals": goals} if goals else {"goals": [], "note": "no goals set yet"}

    async def _refresh_data(self, args: dict[str, Any]) -> dict[str, Any]:
        if self._refresh_hook is None or self._user_id is None:
            raise _ToolInputError("refresh is not available right now")

        built_at = (
            await self._session.execute(select(UserState.built_at).limit(1))
        ).scalar_one_or_none()
        now = datetime.now(UTC)
        if built_at is not None and now - built_at < FRESH_WITHIN:
            return {"status": "fresh", "as_of": built_at.isoformat()}

        key = str(self._user_id)
        last = _last_refresh_at.get(key)
        if last is not None and time.monotonic() - last < _REFRESH_THROTTLE_SECONDS:
            return {"status": "refreshing", "note": "a refresh is already underway"}

        job_id = await self._refresh_hook()
        _last_refresh_at[key] = time.monotonic()
        return {"status": "refreshing", "job_id": job_id, "eta": "a few minutes"}

    async def _save_fact(self, args: dict[str, Any]) -> dict[str, Any]:
        if self._user_id is None:
            raise _ToolInputError("memory is not available right now")
        fact = str(args.get("fact") or "").strip()
        if not fact or len(fact) > 200:
            raise _ToolInputError("fact must be 1-200 characters")

        count = (
            await self._session.execute(
                select(func.jsonb_array_length(UserProfile.facts)).where(
                    UserProfile.user_id == self._user_id
                )
            )
        ).scalar_one_or_none()
        if count is not None and count >= MAX_FACTS:
            raise _ToolInputError(
                "memory is full (20 facts) — ask the user which saved fact to replace"
            )

        entry = {"fact": fact, "saved_at": datetime.now(UTC).date().isoformat()}
        new_entry = func.cast(bindparam("new_entry", value=json.dumps(entry)), JSONB)
        stmt = (
            pg_insert(UserProfile)
            .values(user_id=self._user_id, facts=[entry])
            .on_conflict_do_update(
                index_elements=[UserProfile.user_id],
                set_={
                    "facts": UserProfile.facts.op("||")(new_entry),
                    "updated_at": func.now(),
                },
            )
        )
        await self._session.execute(stmt)
        return {"saved": fact}


class ToolRefusedError(ValueError):
    """A tool (or an injected hook) declined with a user-safe reason —
    surfaced to the model as a toolResult error so Jeff can explain."""


class _ToolInputError(ToolRefusedError):
    """Invalid tool input — same surfacing, internal shorthand."""


def _require_window(args: dict[str, Any], *, prefix: str = "") -> tuple[date, date]:
    """Parse a [start, end] window from ISO dates, both days INCLUSIVE.

    DEMO FIX (diverges from Velm-Main, 2026-12-03). Velm's version returned
    ``end_inclusive + 1 day`` on the belief that `cashflow.py` queries are
    half-open. They are not: ``cashflow._window_filters`` uses
    ``transaction_date <= end`` (the Money Map passes a month's inclusive last
    day). The extra day made every ``get_cashflow`` / ``compare_periods``
    window include the 1st of the following month, which is mortgage and rent
    day: November was reported with two $2,650 mortgage repayments. The model
    supplies an inclusive end ("to 30 June" includes the 30th), and so does
    cashflow.py, so the dates pass through unchanged.
    """
    start = _parse_day(args.get(f"{prefix}start"), f"{prefix}start")
    end_inclusive = _parse_day(args.get(f"{prefix}end"), f"{prefix}end")
    if end_inclusive < start:
        raise _ToolInputError(f"{prefix}end is before {prefix}start")
    if (end_inclusive - start).days > MAX_WINDOW_DAYS:
        raise _ToolInputError(f"window must be {MAX_WINDOW_DAYS} days or fewer")
    return start, end_inclusive


def _parse_day(value: Any, field: str) -> date:
    try:
        return date.fromisoformat(str(value))
    except (ValueError, TypeError) as exc:
        raise _ToolInputError(f"{field} must be a date as YYYY-MM-DD") from exc


def _require_month(args: dict[str, Any]) -> str:
    month = str(args.get("month") or "")
    if not _MONTH_RE.match(month):
        raise _ToolInputError("month must be YYYY-MM")
    return month
