"""Daily cumulative spending series — the dashboard's spending-trend chart.

`GET /api/v1/transactions/daily-series?period=YYYY-MM&compare=YYYY-MM`
`GET /api/v1/transactions/daily-series?start=…&end=…&compare_start=…&compare_end=…`

## Two ways to ask for the same thing

`period`/`compare` name whole calendar months; `start`/`end` (and
`compare_start`/`compare_end`) name arbitrary day ranges. The month form is
shorthand — the route expands it to a range immediately, so there is exactly
one code path underneath and the two can never disagree.

The range form exists because the chart offers windows a month cannot express:
this week against last week, this quarter against the one before. Both series
are indexed by **ordinal within their own range**, which is what allows a
28-day February and a 31-day March, or two 7-day weeks, to be overlaid.

## Why this is not the transaction list

`GET /api/v1/transactions` has no date filter and caps at 200 rows a page. A
month for the target user — a mortgage, a card, groceries, fuel — runs to
several hundred transactions, and the chart compares *two* months, so building
this client-side would mean paginating through a thousand rows to draw one
line. The aggregation is a `GROUP BY` the database does in one pass.

## What "spent" means here

The series plots **consumption only** — the same figure as `m.spend_mtd` in
Jeff's State Block (`sts_engine_service.flows.state_build.split_outflow`).
Mortgage payments, offset transfers, super contributions, tax and inter-account
movements are real outflow but are not spending in any sense the user means,
and counting them was the single most visible wrongness for this audience: a
realistic adult month reported **$8,980.75 spent against a real $1,310.75**.

The two surfaces must agree. If this endpoint totalled outflow while Jeff
quoted consumption, the dashboard and the assistant would give the user
different answers to the same question.

Categories are classified by `api_contracts.categories.spend_class`, whose
documented fallback is that an unknown or missing category counts as
consumption — under-reporting spend is the worse error.
"""

from __future__ import annotations

from datetime import date
from decimal import Decimal
from typing import Annotated

from pydantic import Field

from api_contracts.common import StrictBaseModel, Timestamp

#: Shared by the route and the contract so the query parameter and the response
#: field cannot drift apart.
PERIOD_PATTERN = r"^\d{4}-(0[1-9]|1[0-2])$"

#: A window longer than this is not a shape anyone reads off a dashboard card,
#: and it is where the per-day payload starts to matter. A leap year is the
#: longest window the UI offers, so the cap is one.
MAX_RANGE_DAYS = 366


class DailySpendPoint(StrictBaseModel):
    """Cumulative consumption spend at the end of one day."""

    day: Annotated[
        int,
        Field(
            ge=1,
            le=MAX_RANGE_DAYS,
            description="1-based ordinal within the series' own range, NOT a "
            "day of the month — the two coincide only when the range is a "
            "whole calendar month. Indexing off the range start is what lets "
            "two windows of different lengths (a 28-day February against a "
            "31-day March, this week against last) be overlaid on one axis.",
        ),
    ]
    cumulative: Annotated[
        Decimal,
        Field(
            max_digits=15,
            decimal_places=4,
            description="Running total from the range's first day through "
            "this one, as a positive number. Debits are stored negative; the "
            "sign is flipped here so the chart reads as spend, not as a "
            "falling balance.",
        ),
    ]


class PeriodSeries(StrictBaseModel):
    """One window's cumulative curve."""

    period: Annotated[
        str,
        Field(
            pattern=PERIOD_PATTERN,
            description="The calendar month `start` falls in. Retained for "
            "callers that only ever ask for whole months; a range spanning "
            "or subdividing months should read `start`/`end` instead.",
        ),
    ]
    start: date = Field(description="First day of the window, inclusive.")
    end: date = Field(
        description="Last day the window covers, inclusive — the requested "
        "end, or today for a window still in progress. `points` runs exactly "
        "from `start` to here.",
    )
    total: Annotated[
        Decimal,
        Field(
            max_digits=15,
            decimal_places=4,
            description="Consumption spend across the window — the last "
            "point's cumulative value, or 0 when there are none.",
        ),
    ]
    points: list[DailySpendPoint] = Field(
        description="One point per elapsed day, ascending, with no gaps — a "
        "day with no transactions repeats the previous cumulative value so "
        "the line stays continuous. A window still in progress stops at the "
        "last elapsed day rather than running flat to its end, which would "
        "read as 'stopped spending' instead of 'not over yet'.",
    )


class DailySeriesResponse(StrictBaseModel):
    """GET /api/v1/transactions/daily-series response."""

    primary: PeriodSeries
    comparison: PeriodSeries | None = Field(
        default=None,
        description="Present only when `compare` was supplied.",
    )
    generated_at: Timestamp
    cache_ttl_seconds: Annotated[int, Field(ge=0, le=3600)]
