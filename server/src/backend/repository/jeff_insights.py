"""Jeff insight card reads + status transitions (docs/JEFF_OVERHAUL.md §7.3).

``backend_rw`` has SELECT + UPDATE on ``app.jeff_insights`` (migration 0014
— no INSERT/DELETE: the sts-engine writes cards, rows die via the users
cascade). RLS scopes everything to the request's GUC-bound user.
"""

from __future__ import annotations

import uuid

from db_schema.models.app import JeffInsight
from sqlalchemy import func, select, update
from sqlalchemy.ext.asyncio import AsyncSession

MAX_CARDS = 10

# A card action can only move forward: pending → delivered → dismissed/acted.
_UPDATABLE = ("pending", "delivered")


async def list_pending(session: AsyncSession, *, limit: int = MAX_CARDS) -> list[JeffInsight]:
    """The current user's pending cards, highest score first."""
    stmt = (
        select(JeffInsight)
        .where(JeffInsight.status == "pending")
        .order_by(JeffInsight.score.desc(), JeffInsight.created_at.desc())
        .limit(limit)
    )
    result = await session.execute(stmt)
    return list(result.scalars().all())


async def set_status(session: AsyncSession, insight_id: uuid.UUID, status: str) -> bool:
    """Apply a card action. Returns False when the card doesn't exist for
    this user (RLS) or is already in a terminal state."""
    stmt = (
        update(JeffInsight)
        .where(JeffInsight.id == insight_id, JeffInsight.status.in_(_UPDATABLE))
        .values(status=status)
    )
    if status == "delivered":
        stmt = stmt.values(delivered_at=func.now())
    result = await session.execute(stmt)
    return bool(result.rowcount)  # type: ignore[attr-defined]
