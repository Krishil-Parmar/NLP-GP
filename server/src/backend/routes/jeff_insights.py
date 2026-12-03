"""Jeff insight cards — the in-app proactive feed (docs/JEFF_OVERHAUL.md §7.3).

GET  /api/v1/jeff/insights               — pending cards, score-ranked.
POST /api/v1/jeff/insights/{id}/status   — card action (delivered when shown,
                                           dismissed / acted from the UI).

Read + status-write over worker-populated `app.jeff_insights`, under the
middleware's single-txn + GUC + RLS path. Audited by middleware. Push is NOT
served here — ADR 016's notifications worker owns push.
"""

from __future__ import annotations

import uuid
from typing import Any, cast

from api_contracts.v1.jeff_insights import (
    JeffInsightListResponse,
    JeffInsightResponse,
    UpdateJeffInsightStatusRequest,
    UpdateJeffInsightStatusResponse,
)
from litestar import get, post

from backend.exceptions import ResourceNotFoundError
from backend.repository import jeff_insights as repo


@get("/api/v1/jeff/insights")
async def list_jeff_insights(request: Any) -> JeffInsightListResponse:
    rows = await repo.list_pending(request.state.db_session)
    return JeffInsightListResponse(
        insights=[
            JeffInsightResponse(
                # DB CHECK constraints guarantee the literals; pydantic
                # re-validates at construction.
                id=row.id,
                type=cast("Any", row.type),
                payload={k: v for k, v in row.payload.items() if k != "k"},
                copy_text=row.copy,
                score=row.score,
                status=cast("Any", row.status),
                created_at=row.created_at,
            )
            for row in rows
        ]
    )


@post("/api/v1/jeff/insights/{insight_id:uuid}/status")
async def update_jeff_insight_status(
    request: Any, insight_id: uuid.UUID, data: UpdateJeffInsightStatusRequest
) -> UpdateJeffInsightStatusResponse:
    updated = await repo.set_status(request.state.db_session, insight_id, data.status)
    if not updated:
        raise ResourceNotFoundError("insight not found or already closed")
    return UpdateJeffInsightStatusResponse(id=insight_id, status=data.status)


route_handlers: list[Any] = [list_jeff_insights, update_jeff_insight_status]
