"""GET /api/v1/jeff/summary: the figures the chat screen's header shows.

Read straight from the State Block the pipeline already wrote, so the header
and Jeff are always looking at the same numbers. ``jeff_mode`` tells the web
app which Jeff is answering, so it can label scripted demo replies as such.
"""

from __future__ import annotations

from datetime import date
from typing import Any

from litestar import get

from backend.repository import user_state as state_repo


def jeff_mode(model_id: str | None) -> str:
    if not model_id:
        return "off"
    return "demo" if model_id == "demo" else "live"


def summarize(state: dict[str, Any] | None, *, today: date) -> dict[str, Any]:
    """Pick the header figures out of a State Block. Missing parts become None."""
    state = state or {}
    user = state.get("u") or {}
    sts = state.get("sts") or {}
    next_pay = user.get("next_pay")
    days_to_payday: int | None = None
    if next_pay:
        try:
            days_to_payday = (date.fromisoformat(str(next_pay)[:10]) - today).days
        except ValueError:
            next_pay = None
    return {
        "display_name": user.get("name"),
        "safe_to_spend": sts.get("today"),
        "next_pay_date": next_pay,
        "days_to_payday": days_to_payday,
    }


@get("/api/v1/jeff/summary")
async def jeff_summary(request: Any) -> dict[str, Any]:
    state = await state_repo.latest_user_state(request.state.db_session)
    return {
        **summarize(state, today=date.today()),
        "jeff_mode": jeff_mode(request.app.state.deps.settings.jeff_model_id),
    }


route_handlers = [jeff_summary]
