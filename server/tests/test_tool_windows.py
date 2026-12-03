"""Pins the demo's fix to `jeff_tools._require_window` (see its docstring).

Velm's version added a day to the model's inclusive end date, but cashflow.py
filters with `<= end`, so every month-aligned window also counted the 1st of
the next month: mortgage day.
"""

from __future__ import annotations

import calendar
from datetime import UTC, date, datetime
from decimal import Decimal

import pytest
from sqlalchemy import text

from backend.adapters.db import make_engine, make_session_factory
from backend.config import Settings
from backend.demo.state_build import _months_back
from backend.repository.jeff_tools import JeffToolExecutor, _require_window
from backend.repository.scoped_session import scoped_session


def test_window_end_is_passed_through_inclusive() -> None:
    assert _require_window({"start": "2026-11-01", "end": "2026-11-30"}) == (
        date(2026, 11, 1),
        date(2026, 11, 30),
    )


@pytest.mark.asyncio(loop_scope="session")
async def test_get_cashflow_month_matches_the_monthly_rollup(seeded: Settings) -> None:
    """A calendar month through the tool must equal the categorizer-style
    rollup for that month, to the cent. Before the fix it was off by every
    debit dated the 1st of the following month."""
    month = _months_back(datetime.now(UTC).date(), 1)  # last full month, "YYYY-MM"
    year, mon = map(int, month.split("-"))
    start = date(year, mon, 1)
    last_day = date(year, mon, calendar.monthrange(year, mon)[1])

    engine = make_engine(seeded.database_url)
    try:
        factory = make_session_factory(engine)
        async with scoped_session(factory, user_id=seeded.demo_user_id) as session:
            result, is_error = await JeffToolExecutor(
                session, user_id=seeded.demo_user_id
            ).execute("get_cashflow", {"start": start.isoformat(), "end": last_day.isoformat()})
            rollup = (
                await session.execute(
                    text("SELECT SUM(net_spend) FROM analytics.monthly_spending WHERE month = :m"),
                    {"m": month},
                )
            ).scalar_one()
    finally:
        await engine.dispose()

    assert not is_error, result
    debits = sum(Decimal(v) for v in result["cat"].values())
    assert debits == rollup
    assert result["cat"]["MORTGAGE"] == "2650.00"  # one repayment, not two
