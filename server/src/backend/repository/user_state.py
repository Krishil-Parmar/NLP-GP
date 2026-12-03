"""Helper for the Jeff State Block read (docs/JEFF_OVERHAUL.md §5).

``backend_rw`` has SELECT on ``app.user_state`` (migration 0014); the row is
RLS-scoped on ``app.current_user_id`` which the transaction middleware has
already bound — one row per user, written by the sts-engine pipeline.
"""

from __future__ import annotations

from typing import Any

from db_schema.models.app import UserState
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession


async def latest_user_state(session: AsyncSession) -> dict[str, Any] | None:
    """The current user's State Block JSON, or None (no pipeline run yet)."""
    result = await session.execute(select(UserState.state).limit(1))
    row = result.scalar_one_or_none()
    return row
