"""Litestar app for the standalone Jeff demo.

Same route modules as Velm's streaming function (ADR 021 serves only
``/api/v1/ai/*`` there) plus the insight-card feed the chat screen shows:

    POST   /api/v1/ai/stream                SSE turn (what the web app uses)
    POST   /api/v1/ai/chat                  buffered turn (handy for curl)
    GET    /api/v1/ai/conversations         saved chats (cap 5)
    POST   /api/v1/ai/conversations
    GET    /api/v1/ai/conversations/{id}
    PATCH  /api/v1/ai/conversations/{id}
    DELETE /api/v1/ai/conversations/{id}
    GET    /api/v1/jeff/insights            proactive cards
    GET    /api/v1/jeff/summary             header figures + which Jeff is answering
    POST   /api/v1/jeff/insights/{id}/status
    GET    /health

Run with ``uv run python -m backend`` (see ``backend/__main__.py``).
"""

from __future__ import annotations

from collections.abc import AsyncIterator
from contextlib import AsyncExitStack, asynccontextmanager
from typing import Any

import aioboto3
import structlog
from litestar import Litestar, MediaType, Request, Response, get
from litestar.config.cors import CORSConfig
from litestar.exceptions import HTTPException
from litestar.status_codes import (
    HTTP_400_BAD_REQUEST,
    HTTP_404_NOT_FOUND,
    HTTP_500_INTERNAL_SERVER_ERROR,
)

from backend.adapters.db import make_engine, make_session_factory
from backend.adapters.demo_jeff import ScriptedJeffClient
from backend.adapters.jeff import BedrockJeffClient, DisabledJeffClient, JeffClient
from backend.config import Settings
from backend.deps import Deps
from backend.exceptions import BackendError, ResourceNotFoundError
from backend.middleware.demo_scope import DemoScopeMiddleware
from backend.routes import ai, ai_stream, conversations, jeff_insights, jeff_summary

logger = structlog.get_logger(__name__)


@get("/health")
async def health() -> dict[str, str]:
    return {"status": "ok"}


#: ``JEFF_MODEL_ID`` value that selects the scripted, offline Jeff.
DEMO_MODEL_ID = "demo"


def create_app(settings: Settings | None = None) -> Litestar:
    settings = settings or Settings()
    engine = make_engine(settings.database_url)
    session_factory = make_session_factory(engine)

    @asynccontextmanager
    async def lifespan(app: Litestar) -> AsyncIterator[None]:
        async with AsyncExitStack() as stack:
            app.state.deps = Deps(
                settings=settings,
                session_factory=session_factory,
                jeff_client=await _build_jeff_client(settings, stack),
            )
            try:
                yield
            finally:
                await engine.dispose()

    return Litestar(
        route_handlers=[
            health,
            *ai.route_handlers,
            *ai_stream.route_handlers,
            *conversations.route_handlers,
            *jeff_insights.route_handlers,
            *jeff_summary.route_handlers,
        ],
        middleware=[
            DemoScopeMiddleware(
                session_factory, user_id=settings.demo_user_id, db_role=settings.db_role
            )
        ],
        lifespan=[lifespan],
        cors_config=CORSConfig(
            # `flutter run -d chrome` serves from a random localhost port, so the
            # policy is "any local origin" rather than a fixed list. The demo
            # binds to 127.0.0.1 and is never hosted. `allow_origins` must be
            # emptied explicitly: Litestar defaults it to ["*"], which wins
            # over the regex.
            allow_origins=[],
            allow_origin_regex=r"^https?://(localhost|127\.0\.0\.1)(:\d+)?$",
            allow_methods=["GET", "POST", "PATCH", "DELETE", "OPTIONS"],
            allow_headers=["Content-Type", "Accept"],
            allow_credentials=False,
            max_age=600,
        ),
        exception_handlers={
            BackendError: _render_backend_error,
            HTTPException: _http_exception_handler,
        },
        debug=settings.debug,
        openapi_config=None,
    )


async def _build_jeff_client(settings: Settings, stack: AsyncExitStack) -> JeffClient:
    """Same branch as Velm's ``lambda_handler._build_deps``: a model id means a
    real Bedrock client, no model id means the friendly 'sleeping' reply."""
    if not settings.jeff_model_id:
        logger.warning("jeff_disabled", reason="JEFF_MODEL_ID is empty")
        return DisabledJeffClient()
    if settings.jeff_model_id == DEMO_MODEL_ID:
        # Canned replies for UI work: no AWS session is opened at all.
        logger.warning("jeff_demo", reason="JEFF_MODEL_ID=demo, scripted replies")
        return ScriptedJeffClient()
    session = aioboto3.Session(profile_name=settings.aws_profile)
    bedrock = await stack.enter_async_context(
        session.client("bedrock-runtime", region_name=settings.aws_region)
    )
    logger.info(
        "jeff_enabled",
        model_id=settings.jeff_model_id,
        region=settings.aws_region,
        profile=settings.aws_profile or "(default chain)",
    )
    return BedrockJeffClient(client=bedrock, model_id=settings.jeff_model_id)


def _render_backend_error(request: Request[Any, Any, Any], exc: BackendError) -> Response[Any]:
    if isinstance(exc, ResourceNotFoundError):
        status, code = HTTP_404_NOT_FOUND, "not_found"
    else:
        status, code = HTTP_500_INTERNAL_SERVER_ERROR, "internal_error"
    return Response(
        content={"error": code, "message": str(exc) or code},
        status_code=status,
        media_type=MediaType.JSON,
    )


def _http_exception_handler(
    request: Request[Any, Any, Any], exc: HTTPException
) -> Response[Any]:
    status = int(getattr(exc, "status_code", HTTP_400_BAD_REQUEST))
    return Response(
        content={"error": "error", "message": str(getattr(exc, "detail", "")) or "error"},
        status_code=status,
        media_type=MediaType.JSON,
    )
