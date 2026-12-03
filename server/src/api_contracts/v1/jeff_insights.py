"""Jeff insight cards ("proactive Jeff") contracts — docs/JEFF_OVERHAUL.md §7.

The card feed reads `app.jeff_insights` (pending, score-ranked); card actions
write status transitions back, which feed the engagement loop. In-app only —
push stays with the ADR 016 notifications worker.
"""

from __future__ import annotations

import uuid
from datetime import datetime
from typing import Any, Literal

from api_contracts.common import StrictBaseModel

InsightAction = Literal["delivered", "dismissed", "acted"]


class JeffInsightResponse(StrictBaseModel):
    """One card. `payload` is the structured facts (every number sourced by
    the pipeline); `copy_text` is Jeff-voice text once the polish stage
    writes it (Phase 4) — clients render from `payload` when it is null.
    (Named `copy_text` because `copy` shadows a pydantic method; the DB
    column is `copy`.)"""

    id: uuid.UUID
    type: Literal[
        "over",
        "breach_imminent",
        "anomaly",
        "sub_creep",
        "dup_charge",
        "sts_risk",
        "bill_ahead",
        "win",
    ]
    payload: dict[str, Any]
    copy_text: str | None
    score: float
    status: Literal["pending", "delivered", "dismissed", "acted", "expired"]
    created_at: datetime


class JeffInsightListResponse(StrictBaseModel):
    """GET /api/v1/jeff/insights — pending cards, highest score first."""

    insights: list[JeffInsightResponse]


class UpdateJeffInsightStatusRequest(StrictBaseModel):
    """POST /api/v1/jeff/insights/{id}/status body — a card action."""

    status: InsightAction


class UpdateJeffInsightStatusResponse(StrictBaseModel):
    """200 response — the card's new status."""

    id: uuid.UUID
    status: InsightAction
