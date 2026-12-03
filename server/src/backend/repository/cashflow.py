"""The Money Map's aggregation — one decomposition, five views of it.

## Shape of this module

Two async functions touch the database, and everything that decides what a
number *means* is a pure function over their rows. That split is deliberate:
the SQL is uninteresting and hard to test, the classification is interesting and
trivial to test, and keeping them apart means the rules that make
``$8,980.75`` into ``$1,310.75`` are asserted directly rather than through a
fixture and a round trip.

## One definition, not a fifth copy

``/insights/money-flow`` drops TRANSFER and FEE, ``category-totals`` returns
signed sums with income mixed in, ``daily-series`` is not split-aware and
``search``'s summary is. Every figure here comes from :func:`decompose`, and
every view in the response is derived from the same :class:`CashflowSummary`
instance, so the flow diagram's total and the bridge's opening bar and the trend
bar for the same month are the same number by construction rather than by
coincidence.

RLS scopes every query to the current user through the ``app.current_user_id``
GUC the transaction middleware has already bound, so nothing here filters on
``user_id``.
"""

from __future__ import annotations

import calendar
from dataclasses import dataclass
from datetime import date, timedelta
from decimal import Decimal

from api_contracts.categories import SpendClass, categories_in, spend_class
from api_contracts.v1.cashflow import (
    MAX_FLOW_CATEGORIES,
    MAX_MOVERS,
    ActivityCell,
    ActivityMap,
    BridgeStep,
    BridgeStepKind,
    BridgeTone,
    CashflowFlow,
    CashflowMovers,
    CashflowRhythm,
    CashflowSummary,
    CashflowWindow,
    CategoryAmount,
    CategoryMove,
    FlowLink,
    FlowNode,
    FlowNodeKind,
    RhythmDay,
    TrendGranularity,
)
from db_schema.models.app import Category, Transaction, TransactionSplit
from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

_ZERO = Decimal("0")

#: Kept identical to `spending_series.NOT_CONSUMPTION` and
#: `transaction_query.NOT_CONSUMPTION`. Three definitions of "spent" that drift
#: apart is how two screens start disagreeing about the same month.
_NOT_CONSUMPTION: frozenset[str] = categories_in(
    SpendClass.COMMITTED,
    SpendClass.WEALTH,
    SpendClass.TRANSFER,
    SpendClass.FEE,
)

#: The credit category that is not income. Money arriving from the user's own
#: other account is not earnings, and counting it would let anyone inflate their
#: income by moving cash between two of their own accounts.
_TRANSFER_IN = "TRANSFER_IN"

#: Node id for the per-class bucket that absorbs categories past
#: ``MAX_FLOW_CATEGORIES``. Not a taxonomy member, so it carries no ``key``.
_OTHER = "OTHER"


# ---------------------------------------------------------------------------
# Rows — what the database returns, before anything means anything
# ---------------------------------------------------------------------------


@dataclass(frozen=True, slots=True)
class CategoryRow:
    """One (category, direction) bucket over a window.

    ``category`` is ``None`` for an uncategorised transaction, which is a
    different fact from a category named "Uncategorised" and is kept as such:
    :func:`api_contracts.categories.spend_class` treats missing as CONSUMPTION,
    and that decision belongs in the taxonomy, not in a SQL COALESCE.
    """

    category: str | None
    is_credit: bool
    amount: Decimal
    count: int


@dataclass(frozen=True, slots=True)
class DayRow:
    """One day's consumption."""

    day: date
    amount: Decimal
    count: int


@dataclass(frozen=True, slots=True)
class MonthRow:
    """One month's (category, direction) bucket, for the trend series."""

    month: str
    category: str | None
    is_credit: bool
    amount: Decimal
    count: int


# ---------------------------------------------------------------------------
# Calendar helpers
# ---------------------------------------------------------------------------


def month_bounds(year: int, month: int) -> tuple[date, date]:
    """(first day, last day inclusive) of a calendar month."""
    return date(year, month, 1), date(year, month, calendar.monthrange(year, month)[1])


def month_key(day: date) -> str:
    """`2026-08`."""
    return f"{day.year:04d}-{day.month:02d}"


def quarter_key(day: date) -> str:
    """`2026-Q3`."""
    return f"{day.year:04d}-Q{(day.month - 1) // 3 + 1}"


def add_months(day: date, delta: int) -> date:
    """First of the month ``delta`` months from ``day``'s month."""
    index = day.year * 12 + (day.month - 1) + delta
    return date(index // 12, index % 12 + 1, 1)


def trend_windows(
    granularity: TrendGranularity, periods: int, today: date
) -> list[tuple[str, date, date]]:
    """The ``periods`` buckets ending with the one containing ``today``.

    Oldest first — chart order. Each entry is (label, first day, last day), the
    last day being the bucket's calendar end even when it is in the future;
    :func:`build_window` is what decides how much of it has actually elapsed.
    """
    out: list[tuple[str, date, date]] = []
    if granularity is TrendGranularity.QUARTER:
        # Snap to the quarter containing today, then walk back three months at
        # a time so a quarter is always Jan-Mar / Apr-Jun / Jul-Sep / Oct-Dec
        # rather than a rolling three months, which nobody reconciles against.
        first_month = (today.month - 1) // 3 * 3 + 1
        anchor = date(today.year, first_month, 1)
        for i in range(periods - 1, -1, -1):
            start = add_months(anchor, -3 * i)
            last_month = add_months(start, 2)
            _, end = month_bounds(last_month.year, last_month.month)
            out.append((quarter_key(start), start, end))
        return out

    anchor = date(today.year, today.month, 1)
    for i in range(periods - 1, -1, -1):
        start = add_months(anchor, -i)
        _, end = month_bounds(start.year, start.month)
        out.append((month_key(start), start, end))
    return out


def build_window(start: date, end: date, today: date) -> CashflowWindow:
    """Describe ``start``..``end``, saying honestly how much of it has happened.

    ``end`` is clamped to today for a window still running. A mid-month figure
    presented as a monthly figure is the most common way a finance app misleads
    without stating anything false, and ``is_partial`` is what lets the client
    refuse to do that.
    """
    partial = today < end
    covered_end = min(end, today) if partial else end
    span = (end - start).days + 1
    elapsed = max(0, (covered_end - start).days + 1) if covered_end >= start else 0

    first_of_month, last_of_month = month_bounds(start.year, start.month)
    period = month_key(start) if (start, end) == (first_of_month, last_of_month) else None

    return CashflowWindow(
        start=start,
        end=covered_end if covered_end >= start else start,
        period=period,
        is_partial=partial,
        days_elapsed=elapsed,
        days_in_window=span,
    )


# ---------------------------------------------------------------------------
# Classification — the part that is right or wrong for the user
# ---------------------------------------------------------------------------


def decompose(rows: list[CategoryRow], *, transaction_count: int) -> CashflowSummary:
    """Bucket ``rows`` into the one decomposition every view reads.

    Direction decides first, category second. That order matters: ``UNCATEGORIZED``
    is a member of both the debit and the credit taxonomies, so asking
    ``spend_class`` about a credit would classify money arriving as money spent.
    """
    income = committed = consumption = wealth = fees = _ZERO
    transfers_in = transfers_out = _ZERO

    for row in rows:
        if row.is_credit:
            if row.category == _TRANSFER_IN:
                transfers_in += row.amount
            else:
                income += row.amount
            continue

        match spend_class(row.category):
            case SpendClass.COMMITTED:
                committed += row.amount
            case SpendClass.WEALTH:
                wealth += row.amount
            case SpendClass.FEE:
                fees += row.amount
            case SpendClass.TRANSFER:
                transfers_out += row.amount
            case _:
                consumption += row.amount

    net = income - committed - consumption - wealth - fees

    return CashflowSummary(
        income=income,
        committed=committed,
        consumption=consumption,
        wealth=wealth,
        fees=fees,
        net=net,
        transfers_in=transfers_in,
        transfers_out=transfers_out,
        # Undefined, not zero. A savings rate against no income is a question
        # with no answer, and 0% would be an answer.
        savings_rate=(net / income).quantize(Decimal("0.0001")) if income > 0 else None,
        transaction_count=transaction_count,
    )


def _outflow_rows(rows: list[CategoryRow]) -> list[CategoryRow]:
    """Debits that left the user's net position — i.e. not inter-account moves."""
    return [
        r for r in rows if not r.is_credit and spend_class(r.category) is not SpendClass.TRANSFER
    ]


def build_flow(rows: list[CategoryRow], summary: CashflowSummary) -> CashflowFlow:
    """The Sankey: income sources → income → class → category.

    The class layer is the whole point. Monarch routes income straight to
    categories, so a mortgage payment and a restaurant bill are the same kind of
    band; routing through ``SpendClass`` first says which outflows the user
    could have chosen differently this month and which they could not.

    Conservation holds at every internal node, which the client's layout code
    relies on. Two nodes exist to keep it holding: ``unspent`` carries a surplus
    out of the total, and ``deficit`` feeds a shortfall in — if more left than
    arrived, the difference came from somewhere, and drawing income as though it
    covered everything would be a lie the diagram tells silently.
    """
    nodes: list[FlowNode] = []
    links: list[FlowLink] = []

    # --- layer 0/1: income in -------------------------------------------
    sources = sorted(
        (r for r in rows if r.is_credit and r.category != _TRANSFER_IN and r.amount > 0),
        key=lambda r: r.amount,
        reverse=True,
    )
    for row in sources:
        key = row.category or "OTHER_INCOME"
        node_id = f"income:{key}"
        nodes.append(
            FlowNode(
                id=node_id, kind=FlowNodeKind.INCOME_SOURCE, key=key, depth=0, value=row.amount
            )
        )
        links.append(FlowLink(source=node_id, target="income_total", value=row.amount))

    deficit = -summary.net if summary.net < 0 else _ZERO
    if deficit > 0:
        nodes.append(
            FlowNode(id="deficit", kind=FlowNodeKind.DEFICIT, key=None, depth=0, value=deficit)
        )
        links.append(FlowLink(source="deficit", target="income_total", value=deficit))

    total_in = summary.income + deficit
    nodes.append(
        FlowNode(
            id="income_total", kind=FlowNodeKind.INCOME_TOTAL, key=None, depth=1, value=total_in
        )
    )

    # --- layer 2: classes and what survived ------------------------------
    by_class = {
        SpendClass.COMMITTED: summary.committed,
        SpendClass.CONSUMPTION: summary.consumption,
        SpendClass.WEALTH: summary.wealth,
        SpendClass.FEE: summary.fees,
    }
    for spend, value in by_class.items():
        if value <= 0:
            continue
        node_id = f"class:{spend.value}"
        nodes.append(
            FlowNode(
                id=node_id, kind=FlowNodeKind.SPEND_CLASS, key=spend.value, depth=2, value=value
            )
        )
        links.append(FlowLink(source="income_total", target=node_id, value=value))

    if summary.net > 0:
        nodes.append(
            FlowNode(id="unspent", kind=FlowNodeKind.UNSPENT, key=None, depth=2, value=summary.net)
        )
        links.append(FlowLink(source="income_total", target="unspent", value=summary.net))

    # --- layer 3: categories, with the tail folded rather than dropped ---
    outflow = sorted(_outflow_rows(rows), key=lambda r: r.amount, reverse=True)
    kept = [r for r in outflow if r.amount > 0][:MAX_FLOW_CATEGORIES]
    dropped = [r for r in outflow if r.amount > 0][MAX_FLOW_CATEGORIES:]

    for row in kept:
        spend = spend_class(row.category)
        key = row.category or "UNCATEGORIZED"
        node_id = f"category:{key}"
        nodes.append(
            FlowNode(id=node_id, kind=FlowNodeKind.CATEGORY, key=key, depth=3, value=row.amount)
        )
        links.append(FlowLink(source=f"class:{spend.value}", target=node_id, value=row.amount))

    remainder: dict[SpendClass, Decimal] = {}
    for row in dropped:
        spend = spend_class(row.category)
        remainder[spend] = remainder.get(spend, _ZERO) + row.amount
    for spend, value in remainder.items():
        node_id = f"category:{_OTHER}:{spend.value}"
        nodes.append(
            FlowNode(id=node_id, kind=FlowNodeKind.CATEGORY, key=None, depth=3, value=value)
        )
        links.append(FlowLink(source=f"class:{spend.value}", target=node_id, value=value))

    return CashflowFlow(nodes=nodes, links=links, truncated_categories=len(dropped))


def build_bridge(summary: CashflowSummary) -> list[BridgeStep]:
    """The waterfall, in reading order.

    ``wealth`` is a downward step drawn in a positive tone. That is not an
    inconsistency: the money did leave the transaction account, so the
    arithmetic must subtract it, but it raised the user's net position, so
    colouring it like an overdraft fee would punish the exact behaviour the
    product exists to encourage. Sign and meaning are separate, which is why
    ``tone`` is transmitted rather than inferred from the sign.
    """
    return [
        BridgeStep(
            key="income",
            amount=summary.income,
            kind=BridgeStepKind.START,
            tone=BridgeTone.POSITIVE,
        ),
        BridgeStep(
            key="committed",
            amount=-summary.committed,
            kind=BridgeStepKind.DELTA,
            tone=BridgeTone.NEUTRAL,
        ),
        BridgeStep(
            key="consumption",
            amount=-summary.consumption,
            kind=BridgeStepKind.DELTA,
            tone=BridgeTone.NEGATIVE,
        ),
        BridgeStep(
            key="fees",
            amount=-summary.fees,
            kind=BridgeStepKind.DELTA,
            tone=BridgeTone.NEGATIVE,
        ),
        BridgeStep(
            key="wealth",
            amount=-summary.wealth,
            kind=BridgeStepKind.DELTA,
            tone=BridgeTone.POSITIVE,
        ),
        BridgeStep(
            key="net",
            amount=summary.net,
            kind=BridgeStepKind.TOTAL,
            tone=BridgeTone.POSITIVE if summary.net >= 0 else BridgeTone.NEGATIVE,
        ),
    ]


def build_rhythm(days: list[DayRow], start: date, end: date) -> CashflowRhythm:
    """Daily consumption across the window, gap-free.

    Every day in the window is present, including the ones with nothing on
    them. A calendar that omits empty days silently compresses time, and
    "nothing that week" is the observation the view is most useful for.
    """
    by_day = {row.day: row for row in days}
    out: list[RhythmDay] = []

    day = start
    while day <= end:
        row = by_day.get(day)
        out.append(
            RhythmDay(
                date=day,
                amount=row.amount if row else _ZERO,
                count=row.count if row else 0,
            )
        )
        day += timedelta(days=1)

    return CashflowRhythm(
        days=out,
        max_day_amount=max((d.amount for d in out), default=_ZERO),
    )


async def activity_map(
    session: AsyncSession, *, start: date, end: date
) -> ActivityMap:
    """Consumption by weekday and six-hour block, from the rows that have a time.

    Two counts come back alongside the cells, and they matter more than the
    cells do: `transaction_time` is NULL for every transaction whose provider
    sent only a date, which today is nearly all of them. A caller that plots
    this without checking would render a 3D surface asserting that the user
    spends exclusively between midnight and 6am.

    The partial index from migration 0020 makes the timed query cheap even when
    the table is overwhelmingly untimed.
    """
    amount = _split_aware_amount()
    weekday = (func.extract("isodow", Transaction.transaction_date) - 1).label("weekday")
    block = func.floor(
        func.extract("hour", Transaction.transaction_time) / 6
    ).label("block")

    stmt = (
        _split_aware_from(
            select(
                weekday,
                block,
                func.coalesce(func.sum(func.abs(amount)), 0),
                func.count(func.distinct(Transaction.id)),
            )
        )
        .where(
            *_window_filters(start, end, None),
            Transaction.transaction_time.is_not(None),
            amount < 0,
            func.coalesce(Category.name, "").notin_(tuple(_NOT_CONSUMPTION)),
        )
        .group_by(weekday, block)
    )

    cells = [
        ActivityCell(
            weekday=int(day),
            block=int(b),
            amount=Decimal(total),
            count=int(n),
        )
        for day, b, total, n in (await session.execute(stmt)).all()
    ]

    timed = await session.execute(
        select(func.count(Transaction.id)).where(
            *_window_filters(start, end, None),
            Transaction.transaction_time.is_not(None),
        )
    )
    total = await session.execute(
        select(func.count(Transaction.id)).where(*_window_filters(start, end, None))
    )

    return ActivityMap(
        cells=cells,
        max_amount=max((c.amount for c in cells), default=_ZERO),
        timed_transactions=int(timed.scalar_one()),
        total_transactions=int(total.scalar_one()),
    )


def build_movers(
    current: list[CategoryRow],
    previous: list[CategoryRow],
    comparison: CashflowWindow | None,
) -> CashflowMovers:
    """Every outflow category's change, ranked by how much it moved.

    Ranked by absolute delta rather than by size: the biggest category is
    usually the mortgage and it is the same every month, which is exactly the
    row that tells the user nothing.
    """
    if comparison is None:
        return CashflowMovers(categories=[], comparison=None)

    def by_category(rows: list[CategoryRow]) -> dict[str, Decimal]:
        out: dict[str, Decimal] = {}
        for row in _outflow_rows(rows):
            key = row.category or "UNCATEGORIZED"
            out[key] = out.get(key, _ZERO) + row.amount
        return out

    now, before = by_category(current), by_category(previous)
    moves: list[CategoryMove] = []
    for key in now.keys() | before.keys():
        cur, prev = now.get(key, _ZERO), before.get(key, _ZERO)
        delta = cur - prev
        moves.append(
            CategoryMove(
                category=key,
                spend_class=spend_class(key),
                current=cur,
                previous=prev,
                delta=delta,
                # A category with no history is new, not infinitely increased.
                delta_ratio=(delta / prev).quantize(Decimal("0.0001")) if prev > 0 else None,
            )
        )

    moves.sort(key=lambda m: abs(m.delta), reverse=True)
    return CashflowMovers(categories=moves[:MAX_MOVERS], comparison=comparison)


def build_category_amounts(rows: list[CategoryRow]) -> list[CategoryAmount]:
    """Outflow by category, largest first."""
    merged: dict[str, tuple[Decimal, int]] = {}
    for row in _outflow_rows(rows):
        key = row.category or "UNCATEGORIZED"
        amount, count = merged.get(key, (_ZERO, 0))
        merged[key] = (amount + row.amount, count + row.count)
    return sorted(
        (
            CategoryAmount(category=key, spend_class=spend_class(key), amount=amount, count=count)
            for key, (amount, count) in merged.items()
        ),
        key=lambda c: c.amount,
        reverse=True,
    )


def reconstruct_balances(
    current_balance: Decimal, movements: dict[date, Decimal], start: date, end: date
) -> list[tuple[date, Decimal]]:
    """Closing balance for each day in the window, walked back from today.

    Velm stores no balance history, so the series is derived: the balance after
    the last day in the window is what the provider reports now, and each
    earlier day is the one after it minus that day's net movement. Exact for an
    account whose value only changes when a transaction moves it, retroactive to
    the first day the product ever ran, and it stores nothing that could go
    stale — which the alternative, a snapshot table, cannot say. A derived table
    is a standing refresh obligation, and one has already gone quietly empty in
    this codebase and broken a feature downstream of it.

    ``movements`` are signed as stored: credits positive, debits negative.
    """
    if end < start:
        return []
    out: list[tuple[date, Decimal]] = []
    running = current_balance
    day = end
    while day >= start:
        out.append((day, running))
        running -= movements.get(day, _ZERO)
        day -= timedelta(days=1)
    out.reverse()
    return out


# ---------------------------------------------------------------------------
# Queries
# ---------------------------------------------------------------------------


def _split_aware_amount():
    """The leg's amount where a transaction is split, the transaction's where not.

    A LEFT JOIN, never an INNER one. The inner join is the tempting mistake and
    it quietly reduces a user's spending to only the rows they had bothered to
    split.
    """
    return func.coalesce(TransactionSplit.amount, Transaction.amount)


def _split_aware_from(stmt):
    return (
        stmt.select_from(Transaction)
        .outerjoin(TransactionSplit, TransactionSplit.transaction_id == Transaction.id)
        .outerjoin(
            Category,
            Category.id == func.coalesce(TransactionSplit.category_id, Transaction.category_id),
        )
    )


def _window_filters(start: date, end: date, account_id: str | None):
    """Predicates shared by every rollup, so an account view and the whole-user
    view can never be filtering differently."""
    clauses = [
        Transaction.transaction_date >= start,
        Transaction.transaction_date <= end,
        # Hidden means the user asked for it to stop counting. A report that
        # ignored that would make the control meaningless.
        Transaction.is_hidden.is_(False),
    ]
    if account_id is not None:
        clauses.append(Transaction.bank_account_id == account_id)
    return clauses


async def category_rollup(
    session: AsyncSession, *, start: date, end: date, account_id: str | None = None
) -> list[CategoryRow]:
    """Every (category, direction) bucket over the window, split-aware.

    One query serves the summary, the flow diagram, the bridge, the movers and
    the per-category breakdown — they are five readings of the same rows, and
    computing them separately is how they would come to disagree.

    ``account_id`` narrows the same query to one account rather than there being
    a second function to keep in step with this one.
    """
    amount = _split_aware_amount()
    # One labelled object, used in both clauses. Building `(amount > 0)` twice
    # renders two different bind placeholders — `> $1` in the SELECT, `> $5` in
    # the GROUP BY — and Postgres compares grouped expressions structurally, so
    # it rejects the query as ungrouped rather than matching them up.
    is_credit = (amount > 0).label("is_credit")
    stmt = (
        _split_aware_from(
            select(
                Category.name,
                is_credit,
                func.coalesce(func.sum(func.abs(amount)), 0),
                func.count(func.distinct(Transaction.id)),
            )
        )
        .where(*_window_filters(start, end, account_id), amount != 0)
        .group_by(Category.name, is_credit)
    )

    return [
        CategoryRow(category=name, is_credit=bool(credit), amount=Decimal(total), count=int(n))
        for name, credit, total, n in (await session.execute(stmt)).all()
    ]


async def transaction_count(
    session: AsyncSession, *, start: date, end: date, account_id: str | None = None
) -> int:
    """Distinct transactions in the window.

    Counted separately rather than summed off :func:`category_rollup`, whose
    groups double-count a split transaction — correctly, since it really does
    touch two categories, but not when the question is how many transactions
    there were.
    """
    stmt = select(func.count(Transaction.id)).where(*_window_filters(start, end, account_id))
    return int((await session.execute(stmt)).scalar_one())


async def daily_consumption(
    session: AsyncSession, *, start: date, end: date
) -> list[DayRow]:
    """Consumption per day, for the rhythm calendar.

    Consumption specifically, not outflow: the question is when discretionary
    money leaves, and a mortgage debit on the first of the month would dominate
    the colour scale and hide the pattern entirely.
    """
    amount = _split_aware_amount()
    stmt = (
        _split_aware_from(
            select(
                Transaction.transaction_date,
                func.coalesce(func.sum(func.abs(amount)), 0),
                func.count(func.distinct(Transaction.id)),
            )
        )
        .where(
            *_window_filters(start, end, None),
            amount < 0,
            # The IS NULL arm is load-bearing: `NULL NOT IN (...)` is NULL in
            # SQL, not TRUE, so `notin_` alone drops every uncategorised debit —
            # which the taxonomy counts as consumption.
            func.coalesce(Category.name, "").notin_(tuple(_NOT_CONSUMPTION)),
        )
        .group_by(Transaction.transaction_date)
        .order_by(Transaction.transaction_date)
    )

    return [
        DayRow(day=day, amount=Decimal(total), count=int(n))
        for day, total, n in (await session.execute(stmt)).all()
    ]


async def monthly_rollup(
    session: AsyncSession, *, start: date, end: date, account_id: str | None = None
) -> list[MonthRow]:
    """(month, category, direction) buckets across a span, for the trend series.

    Always grouped by month, never by quarter: folding months into quarters is a
    pure function, and one SQL shape that both granularities share cannot drift
    the way two shapes would.
    """
    amount = _split_aware_amount()
    month = func.to_char(Transaction.transaction_date, "YYYY-MM").label("month")
    # See `category_rollup` on why these are labelled objects reused across
    # clauses rather than rebuilt.
    is_credit = (amount > 0).label("is_credit")
    stmt = (
        _split_aware_from(
            select(
                month,
                Category.name,
                is_credit,
                func.coalesce(func.sum(func.abs(amount)), 0),
                func.count(func.distinct(Transaction.id)),
            )
        )
        .where(*_window_filters(start, end, account_id), amount != 0)
        .group_by(month, Category.name, is_credit)
    )

    return [
        MonthRow(
            month=m,
            category=name,
            is_credit=bool(credit),
            amount=Decimal(total),
            count=int(n),
        )
        for m, name, credit, total, n in (await session.execute(stmt)).all()
    ]


async def monthly_transaction_counts(
    session: AsyncSession, *, start: date, end: date, account_id: str | None = None
) -> dict[str, int]:
    """Distinct transactions per month — see :func:`transaction_count`."""
    month = func.to_char(Transaction.transaction_date, "YYYY-MM").label("month")
    stmt = (
        select(month, func.count(Transaction.id))
        .where(*_window_filters(start, end, account_id))
        .group_by(month)
    )
    return {m: int(n) for m, n in (await session.execute(stmt)).all()}


async def daily_net_movement(
    session: AsyncSession, *, account_id: str, start: date, end: date
) -> dict[date, Decimal]:
    """Signed net movement per day on one account, for balance reconstruction.

    Not split-aware, and deliberately: splits redistribute a transaction across
    categories without changing what hit the account, so summing legs here would
    be summing the same money twice. Hidden transactions count too — hiding a
    row from a report does not un-move the money.
    """
    stmt = (
        select(Transaction.transaction_date, func.sum(Transaction.amount))
        .where(
            Transaction.bank_account_id == account_id,
            Transaction.transaction_date >= start,
            Transaction.transaction_date <= end,
        )
        .group_by(Transaction.transaction_date)
    )
    return {day: Decimal(total) for day, total in (await session.execute(stmt)).all()}


def fold_months(
    rows: list[MonthRow],
    windows: list[tuple[str, date, date]],
    counts: dict[str, int],
    granularity: TrendGranularity,
    today: date,
) -> list[tuple[str, CashflowWindow, CashflowSummary]]:
    """Turn month buckets into trend points at the requested granularity.

    Pure, so the quarter arithmetic is tested without a database — and so a
    quarter is provably the sum of its three months rather than a separate query
    that could answer differently.
    """
    by_month: dict[str, list[CategoryRow]] = {}
    for row in rows:
        by_month.setdefault(row.month, []).append(
            CategoryRow(
                category=row.category,
                is_credit=row.is_credit,
                amount=row.amount,
                count=row.count,
            )
        )

    out: list[tuple[str, CashflowWindow, CashflowSummary]] = []
    for label, start, end in windows:
        keys = [month_key(m) for m in months_between(start, end)]
        bucket = [r for k in keys for r in by_month.get(k, [])]
        out.append(
            (
                label,
                build_window(start, end, today),
                decompose(bucket, transaction_count=sum(counts.get(k, 0) for k in keys)),
            )
        )
    return out


def months_between(start: date, end: date) -> list[date]:
    """First-of-month for every month the span touches."""
    out: list[date] = []
    cursor = date(start.year, start.month, 1)
    while cursor <= end:
        out.append(cursor)
        cursor = add_months(cursor, 1)
    return out
