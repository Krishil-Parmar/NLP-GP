"""Money Map — one decomposition of a period, five views of it.

`GET /api/v1/cashflow?period=YYYY-MM[&compare=YYYY-MM]`
`GET /api/v1/cashflow?start=…&end=…[&compare_start=…&compare_end=…]`
`GET /api/v1/cashflow/trend?periods=12&granularity=month|quarter`
`GET /api/v1/accounts/{account_id}/activity?start=…&end=…`

## Why this endpoint exists at all

Four surfaces already aggregate the same transactions, and they disagree:

  - ``/insights/money-flow``          drops TRANSFER **and FEE** entirely
  - ``/transactions/category-totals`` signed sums, income mixed in as positives
  - ``/transactions/daily-series``    consumption magnitudes, *not* split-aware
  - ``/transactions/search`` summary  consumption, split-aware

Any one of them is defensible on its own. Together they mean the same month has
four totals. A screen that draws a flow diagram, a bridge and a trend bar for
one period cannot be built on that — the user reads three numbers that should be
identical and concludes the product cannot add up.

So this module defines the decomposition **once**, and every view in the
response is derived from it rather than computed alongside it.

## The identity

::

    income - committed - consumption - wealth - fees  =  net

Three deliberate choices sit inside that line.

**TRANSFER is on neither side.** Money moving between the user's own accounts
is not income and not an outflow; it only looks like a payment because the CDR
feed cannot tell. It is reported separately (``transfers_in`` /
``transfers_out``) so the figure is visible without contaminating the identity.

**FEE is its own bucket**, not folded into consumption and not dropped the way
``money_flow`` drops it today. Dishonour fees and payday lending are small
amounts carrying outsized signal; burying them in consumption hides the one
class of spending the product most wants to surface.

**WEALTH is subtracted but is not a loss.** Investment, super and offset
transfers leave the transaction account, so the arithmetic must subtract them —
but they raise the user's net position. Presentation carries that distinction
(see ``BridgeStep.tone``); the arithmetic does not get to lie about it.

## Consumption, not outflow

``consumption`` is what "how much did I spend" means, per
``api_contracts.categories.spend_class``. For a realistic adult month, summing
every debit reports **$8,980.75 against a real $1,310.75** — the mortgage, the
investment transfer and super are all real outflow and none of them is spending.
That defect is why ``SpendClass`` exists, and every bucket here is derived from
``categories_in(...)`` rather than a hand-rolled set, so there is one taxonomy
and not a fifth copy of it.

## Money as strings

Every amount is a ``Decimal`` and crosses the wire as a JSON string. The Flutter
client parses with ``parseMoney``; ``double.parse`` on a currency figure is a
bug waiting for a large balance.
"""

from __future__ import annotations

from datetime import date
from decimal import Decimal
from enum import StrEnum
from typing import Annotated, Literal

from pydantic import Field

from api_contracts.categories import SpendClass
from api_contracts.common import StrictBaseModel, Timestamp
from api_contracts.v1.spending_series import MAX_RANGE_DAYS, PERIOD_PATTERN

__all__ = [
    "MAX_FLOW_CATEGORIES",
    "MAX_MOVERS",
    "MAX_RANGE_DAYS",
    "MAX_TREND_PERIODS",
    "PERIOD_PATTERN",
    "AccountActivityResponse",
    "ActivityCell",
    "ActivityMap",
    "BalancePoint",
    "BalanceSeriesStatus",
    "BridgeStep",
    "BridgeStepKind",
    "BridgeTone",
    "CashflowFlow",
    "CashflowMovers",
    "CashflowResponse",
    "CashflowRhythm",
    "CashflowSummary",
    "CashflowTrendResponse",
    "CashflowWindow",
    "CategoryAmount",
    "CategoryMove",
    "FlowLink",
    "FlowNode",
    "FlowNodeKind",
    "RhythmDay",
    "TrendGranularity",
    "TrendPoint",
]

#: Two years of months, or six years of quarters. Past this the bars are
#: narrower than the gaps between them and the chart stops being readable.
MAX_TREND_PERIODS = 24

#: Categories carried in the flow diagram's outermost layer. Beyond this the
#: bands are thinner than their own labels; the remainder is folded into a
#: single "Other" node per class rather than being dropped.
MAX_FLOW_CATEGORIES = 8

#: Rows in the movers chart. It answers "what changed", and a ranked list past
#: about a dozen rows stops being a ranking and becomes a table.
MAX_MOVERS = 12

#: Amounts follow `app.transactions.amount` — NUMERIC(15, 4). Aggregates of a
#: year of transactions need the headroom, and matching the column exactly means
#: no rounding happens on the way out.
_Money = Annotated[Decimal, Field(max_digits=15, decimal_places=4)]

#: A ratio, not a percentage: 0.15 means +15%. Wide enough for the degenerate
#: case where a near-zero previous period makes a delta enormous.
_Ratio = Annotated[Decimal, Field(max_digits=12, decimal_places=4)]


class TrendGranularity(StrEnum):
    """How the trend series buckets time."""

    MONTH = "month"
    QUARTER = "quarter"


class FlowNodeKind(StrEnum):
    """What a flow-diagram node represents.

    The client needs this to label and colour a node without parsing its id.
    """

    INCOME_SOURCE = "income_source"
    """A credit category — salary, dividends, a refund. Layer 0."""

    INCOME_TOTAL = "income_total"
    """The single node every income source feeds into. Layer 1."""

    SPEND_CLASS = "spend_class"
    """COMMITTED / CONSUMPTION / WEALTH / FEE. Layer 2, and the reason this
    diagram says something Monarch's does not: routing income through the
    economic classification before the categories means a mortgage payment and
    a restaurant bill are visibly different kinds of thing."""

    CATEGORY = "category"
    """A debit category inside its class. Layer 3."""

    DEFICIT = "deficit"
    """A shortfall drawn from money that was already there. Layer 0, alongside
    the income sources.

    Present only when more left than arrived. Without it the diagram would show
    income covering outflow it did not cover — a lie the picture tells silently,
    since the bands would simply be drawn to fit. If the month ran a deficit,
    the difference came from somewhere, and the flow says so."""

    UNSPENT = "unspent"
    """What survived the period. Layer 2, alongside the classes.

    Drawn as a flow that continues rather than as an absence, deliberately: the
    same figure framed as "money you did not spend" reads as a loss, and the
    product should not punish the behaviour it is trying to encourage."""


class BridgeStepKind(StrEnum):
    """Whether a waterfall step is a bar from zero or a floating delta."""

    START = "start"
    DELTA = "delta"
    TOTAL = "total"


class BridgeTone(StrEnum):
    """The economic reading of a step — *not* a colour.

    The client maps this onto its own semantic tokens. It exists because the
    sign of an amount is not its meaning: ``wealth`` is negative and
    ``POSITIVE`` at once, and a client left to infer tone from the sign would
    paint money moved to super in the same red as an overdraft fee.
    """

    POSITIVE = "positive"
    NEGATIVE = "negative"
    NEUTRAL = "neutral"


class BalanceSeriesStatus(StrEnum):
    """Why an account's balance line is or is not present."""

    RECONSTRUCTED = "reconstructed"
    """Walked backwards from the live balance through the ledger. Exact for an
    account whose value only changes when a transaction moves it."""

    UNAVAILABLE_NO_BALANCE = "unavailable_no_balance"
    """The provider returned no balance, so there is nothing to walk back from.
    The series is empty and the client must say so rather than drawing a line
    from zero."""


class CashflowWindow(StrictBaseModel):
    """The span a set of figures covers."""

    start: date = Field(description="First day, inclusive.")
    end: date = Field(
        description="Last day the figures cover, inclusive. For a period still "
        "running this is today, not the period's final day — the difference is "
        "what makes `is_partial` meaningful.",
    )
    period: Annotated[str, Field(pattern=PERIOD_PATTERN)] | None = Field(
        default=None,
        description="The calendar month, when the window is exactly one. Null "
        "for quarters and arbitrary ranges.",
    )
    is_partial: bool = Field(
        description="True when the window's calendar span has not finished. A "
        "mid-month total presented as a monthly total is the most common way a "
        "finance app misleads without stating anything false.",
    )
    days_elapsed: Annotated[int, Field(ge=0, le=MAX_RANGE_DAYS)]
    days_in_window: Annotated[int, Field(ge=1, le=MAX_RANGE_DAYS)]


class CashflowSummary(StrictBaseModel):
    """The decomposition. Every view in this module derives from one of these.

    The identity ``income - committed - consumption - wealth - fees == net``
    holds on every instance, and a backend test asserts it rather than trusting
    it.
    """

    income: _Money = Field(
        description="Credits, excluding TRANSFER_IN. Positive.",
    )
    committed: _Money = Field(
        description="Recurring obligations that cannot be changed this month — "
        "housing, tax, insurance, debt service. Positive magnitude.",
    )
    consumption: _Money = Field(
        description="Money consumed. This is what 'how much did I spend' "
        "means. Positive magnitude.",
    )
    wealth: _Money = Field(
        description="Money moved to the user's future self — investing, super, "
        "offset. Positive magnitude. Subtracted from income like any other "
        "outflow, because it did leave the account.",
    )
    fees: _Money = Field(
        description="Penalties and high-cost credit. Positive magnitude. Kept "
        "separate rather than folded into consumption: small amounts, outsized "
        "signal.",
    )
    net: _Money = Field(
        description="income - committed - consumption - wealth - fees. Signed; "
        "negative means the period consumed more than it earned.",
    )
    transfers_in: _Money = Field(
        description="TRANSFER_IN. Reported, never netted into income — it is "
        "the user's own money arriving from their own account.",
    )
    transfers_out: _Money = Field(
        description="TRANSFER_OUT. Reported, never netted into outflow.",
    )
    savings_rate: _Ratio | None = Field(
        default=None,
        description="net / income, as a ratio. Null when income is zero — a "
        "savings rate against no income is not 0%, it is undefined, and "
        "rendering it as 0% would state something false.",
    )
    transaction_count: Annotated[int, Field(ge=0)]

    @property
    def total_outflow(self) -> Decimal:
        """Everything that left, excluding transfers. Not part of the identity —
        offered because "what left the account" is a different question from
        "what did I spend", and the screen answers both."""
        return self.committed + self.consumption + self.wealth + self.fees


class FlowNode(StrictBaseModel):
    """One node in the flow diagram."""

    id: Annotated[str, Field(min_length=1, max_length=64)] = Field(
        description="Stable within a response; `FlowLink` endpoints reference "
        "it. Shaped `income:SALARY`, `income_total`, `class:CONSUMPTION`, "
        "`category:GROCERIES`, `unspent`.",
    )
    kind: FlowNodeKind
    key: Annotated[str, Field(min_length=1, max_length=48)] | None = Field(
        default=None,
        description="The canonical category or SpendClass name, for the client "
        "to label and pick an icon from. Null for `income_total` and "
        "`unspent`, which are not taxonomy members. Deliberately not a display "
        "string — labelling is the client's job and it already has "
        "`categoryLabel()`.",
    )
    depth: Annotated[int, Field(ge=0, le=3)] = Field(
        description="Layer, left to right: 0 income sources, 1 total income, "
        "2 classes and unspent, 3 categories.",
    )
    value: _Money = Field(description="Positive magnitude flowing through.")


class FlowLink(StrictBaseModel):
    """A band between two nodes."""

    source: Annotated[str, Field(min_length=1, max_length=64)]
    target: Annotated[str, Field(min_length=1, max_length=64)]
    value: _Money


class CashflowFlow(StrictBaseModel):
    """The Sankey's data.

    Conservation holds: at every node that is neither a source nor a sink, the
    inbound link values sum to the outbound ones. The client's layout code
    depends on it, and asserts it.
    """

    nodes: list[FlowNode]
    links: list[FlowLink]
    truncated_categories: Annotated[int, Field(ge=0)] = Field(
        default=0,
        description="How many categories were folded into per-class 'Other' "
        "nodes to stay under MAX_FLOW_CATEGORIES. Surfaced rather than "
        "silently dropped — a diagram that quietly omits rows is worse than "
        "one that says it did.",
    )


class BridgeStep(StrictBaseModel):
    """One step of the waterfall, in order."""

    key: Literal[
        "income", "committed", "consumption", "wealth", "fees", "net"
    ]
    amount: _Money = Field(
        description="Signed as it acts on the running total: income positive, "
        "every outflow negative.",
    )
    kind: BridgeStepKind
    tone: BridgeTone


class RhythmDay(StrictBaseModel):
    """One day's consumption."""

    date: date
    amount: _Money = Field(description="Consumption only, positive magnitude.")
    count: Annotated[int, Field(ge=0)]


class CashflowRhythm(StrictBaseModel):
    """When money leaves, as weekday against week.

    Seven rows and one column per week, so a month is a 7x5 block a person can
    read the way they read a calendar — the Saturday row, the week a habit
    changed. Grouped into month blocks where the window spans more than one.

    Colour encodes magnitude, which is low on the Cleveland-McGill ranking, and
    that is fine: this view is for spotting a pattern, not for comparing two
    quantities.
    """

    days: list[RhythmDay] = Field(
        description="One entry per day in the window, ascending, gap-free — a "
        "day with no spending is present with zero. A missing day and a "
        "zero-spend day are different facts and the calendar must show both.",
    )
    max_day_amount: _Money = Field(
        description="The largest single day, so the client can scale its colour "
        "ramp without a second pass over `days`.",
    )


class ActivityCell(StrictBaseModel):
    """One weekday and one six-hour block of it."""

    weekday: Annotated[
        int,
        Field(ge=0, le=6, description="Monday = 0, matching `date.weekday()`."),
    ]
    block: Annotated[
        int,
        Field(
            ge=0,
            le=3,
            description="Six-hour block: 0 is 00:00-06:00, 3 is 18:00-24:00. "
            "Six hours rather than the hour because a bank feed's timing is "
            "not precise enough to justify 24 buckets, and morning / afternoon "
            "/ evening / overnight is the granularity people actually reason "
            "about their own habits at.",
        ),
    ]
    amount: _Money
    count: Annotated[int, Field(ge=0)]


class ActivityMap(StrictBaseModel):
    """Spending by weekday against time of day.

    ## This is usually empty, and that is the honest answer

    Velm records a transaction's time only when the provider sends a real one
    (`app.transactions.transaction_time`, migration 0020). Australian bank
    containers do not: Yodlee returns `transactionDateTime` as exactly midnight
    UTC, so `parse_provider_time` maps it to NULL rather than storing a 12am
    that cannot be told from a real one.

    `timed_transactions` against `total_transactions` is therefore the
    load-bearing pair. A client must check it before drawing: with no times, a
    surface built on this data would put every dollar in the 00:00-06:00 block
    and report, in a confident-looking 3D chart, that the user does all their
    shopping in the middle of the night.
    """

    cells: list[ActivityCell] = Field(
        description="One entry per (weekday, block) with spending. Absent "
        "combinations are genuinely absent — the client fills the grid.",
    )
    max_amount: _Money
    timed_transactions: Annotated[
        int,
        Field(
            ge=0,
            description="Transactions in the window that carried a real time. "
            "Zero means the chart cannot be drawn, not that nothing was spent.",
        ),
    ]
    total_transactions: Annotated[
        int,
        Field(ge=0, description="The denominator, so the client can say how "
              "much of the period it is actually describing."),
    ]

    @property
    def has_times(self) -> bool:
        return self.timed_transactions > 0


class CategoryAmount(StrictBaseModel):
    """One category's total over a window."""

    category: Annotated[str, Field(min_length=1, max_length=48)] = Field(
        description="Canonical taxonomy name, e.g. `GROCERIES`.",
    )
    spend_class: SpendClass
    amount: _Money = Field(description="Positive magnitude.")
    count: Annotated[int, Field(ge=0)]


class CategoryMove(StrictBaseModel):
    """A category's change between two windows.

    A number with nothing to compare it against is not information. This is the
    pie chart's replacement: both level and change encoded as position on a
    common scale, which is the empirical reason to prefer it over angle or area.
    """

    category: Annotated[str, Field(min_length=1, max_length=48)]
    spend_class: SpendClass
    current: _Money
    previous: _Money
    delta: _Money = Field(description="current - previous. Signed.")
    delta_ratio: _Ratio | None = Field(
        default=None,
        description="delta / previous. Null when the previous window had "
        "nothing in this category — that is a new category, not an infinite "
        "increase, and the client should say 'new' rather than a percentage.",
    )


class CashflowMovers(StrictBaseModel):
    """What changed, ranked by absolute delta."""

    categories: list[CategoryMove] = Field(max_length=MAX_MOVERS)
    comparison: CashflowWindow | None = Field(
        default=None,
        description="The window `previous` figures came from. Null when no "
        "comparison was requested, in which case `categories` is empty — the "
        "chart is hidden rather than drawn against zeroes.",
    )


class CashflowResponse(StrictBaseModel):
    """GET /api/v1/cashflow.

    One request, one database transaction, one decomposition. The alternative —
    a call per chart — would let two views of the same period return figures
    computed milliseconds apart from different filters, which is precisely the
    problem this endpoint exists to end.
    """

    window: CashflowWindow
    summary: CashflowSummary
    comparison: CashflowSummary | None = Field(
        default=None,
        description="The comparison window's decomposition, when one was asked "
        "for.",
    )
    flow: CashflowFlow
    bridge: list[BridgeStep]
    rhythm: CashflowRhythm
    activity: ActivityMap
    movers: CashflowMovers
    generated_at: Timestamp


class TrendPoint(StrictBaseModel):
    """One bucket of the trend series.

    Carries a full `CashflowSummary` rather than a couple of totals, so the
    identity holds per point and the trend cannot drift from the period view of
    the same month.
    """

    label: Annotated[str, Field(min_length=1, max_length=16)] = Field(
        description="`2026-08` for a month, `2026-Q3` for a quarter. A key, "
        "not a display string.",
    )
    window: CashflowWindow
    summary: CashflowSummary


class CashflowTrendResponse(StrictBaseModel):
    """GET /api/v1/cashflow/trend.

    Separate from `CashflowResponse` because it invalidates differently, not
    because it is a different chart: changing the selected period must not
    refetch twelve months of history that did not change.
    """

    granularity: TrendGranularity
    points: list[TrendPoint] = Field(max_length=MAX_TREND_PERIODS)
    generated_at: Timestamp


class BalancePoint(StrictBaseModel):
    """An account's closing balance on one day."""

    date: date
    balance: _Money = Field(description="Signed — a credit card runs negative.")


class AccountActivityResponse(StrictBaseModel):
    """GET /api/v1/accounts/{account_id}/activity.

    The transactions themselves are deliberately absent: `/transactions/search`
    already returns them filtered by `account_ids`, with paging, sorting and its
    own summary. Duplicating that here would create a second ledger endpoint to
    keep in step with the first.

    ## The balance line is reconstructed, not stored

    Velm persists no account table and no balance history. The series is walked
    backwards from the live balance through the ledger, which is exact for an
    account whose value only moves when a transaction moves it, works
    retroactively from the first day the product ran, and stores nothing that
    could go stale. For an account whose value drifts without transactions — a
    share portfolio, super — it would be wrong, so `balance_status` says how the
    line was produced and the client is expected to show that.
    """

    account_id: Annotated[str, Field(min_length=1, max_length=128)]
    display_name: Annotated[str, Field(min_length=1, max_length=128)]
    masked_number: Annotated[str, Field(max_length=64)] | None = None
    currency: Annotated[str, Field(min_length=3, max_length=3)]
    current_balance: _Money | None = Field(
        default=None,
        description="As reported by the provider right now. Null is a real "
        "answer — some accounts report none — and must render as an em-dash, "
        "never as zero.",
    )
    window: CashflowWindow
    summary: CashflowSummary
    balance_series: list[BalancePoint] = Field(
        description="Ascending, one point per day, gap-free. Empty when "
        "`balance_status` is not `reconstructed`.",
    )
    balance_status: BalanceSeriesStatus
    by_category: list[CategoryAmount] = Field(
        description="Outflow by category over the window, descending.",
    )
    monthly: list[TrendPoint] = Field(
        max_length=MAX_TREND_PERIODS,
        description="In/out per month across the window, for the longer view.",
    )
    generated_at: Timestamp
