"""Saved Jeff conversations — CRUD (ADR 021, migration 0021).

    GET    /api/v1/ai/conversations         — the sidebar
    POST   /api/v1/ai/conversations         — new (409 at the cap)
    GET    /api/v1/ai/conversations/{id}    — full transcript
    PATCH  /api/v1/ai/conversations/{id}    — rename
    DELETE /api/v1/ai/conversations/{id}    — remove

All under ``/api/v1/ai/`` on purpose: that prefix is what CloudFront routes to
the streaming function, so the list and the turn that appends to it are served
by the same deployable, running as the same ``jeff_ro`` role, and cannot drift
apart. Every route rides the middleware's single-transaction + GUC + RLS path
and is audit-logged like any other data access.
"""

from __future__ import annotations

from typing import Any

from api_contracts.v1.conversations import (
    MAX_CONVERSATIONS,
    ConversationDetail,
    ConversationLimitReached,
    ConversationSummary,
    CreateConversationRequest,
    ListConversationsResponse,
    RenameConversationRequest,
)
from litestar import Response, delete, get, patch, post
from litestar.status_codes import HTTP_409_CONFLICT

from backend.exceptions import ResourceNotFoundError
from backend.repository import conversations as repo


@get("/api/v1/ai/conversations")
async def list_conversations(request: Any) -> ListConversationsResponse:
    return ListConversationsResponse(
        conversations=await repo.list_conversations(request.state.db_session)
    )


@post("/api/v1/ai/conversations")
async def create_conversation(
    request: Any, data: CreateConversationRequest
) -> Response[ConversationSummary | ConversationLimitReached]:
    """A sixth conversation is refused, not accommodated by deleting the oldest.

    The 409 carries the existing five so the client can offer "which should I
    replace?" without a second round trip.
    """
    session = request.state.db_session
    try:
        summary = await repo.create_conversation(
            session,
            user_id=request.state.app_user_id,
            title=data.title or "New chat",
        )
    except repo.ConversationLimitError:
        return Response(
            ConversationLimitReached(
                message=(
                    f"You can keep {MAX_CONVERSATIONS} saved chats. "
                    "Delete one to start another."
                ),
                conversations=await repo.list_conversations(session),
            ),
            status_code=HTTP_409_CONFLICT,
        )
    return Response(summary)


@get("/api/v1/ai/conversations/{conversation_id:str}")
async def get_conversation(request: Any, conversation_id: str) -> ConversationDetail:
    try:
        return await repo.get_conversation(request.state.db_session, conversation_id)
    except repo.ConversationNotFound as exc:
        raise ResourceNotFoundError("conversation not found") from exc


@patch("/api/v1/ai/conversations/{conversation_id:str}")
async def rename_conversation(
    request: Any, conversation_id: str, data: RenameConversationRequest
) -> ConversationSummary:
    try:
        return await repo.rename_conversation(
            request.state.db_session, conversation_id=conversation_id, title=data.title
        )
    except repo.ConversationNotFound as exc:
        raise ResourceNotFoundError("conversation not found") from exc


@delete("/api/v1/ai/conversations/{conversation_id:str}", status_code=204)
async def delete_conversation(request: Any, conversation_id: str) -> None:
    try:
        await repo.delete_conversation(request.state.db_session, conversation_id)
    except repo.ConversationNotFound as exc:
        raise ResourceNotFoundError("conversation not found") from exc


route_handlers: list[Any] = [
    list_conversations,
    create_conversation,
    get_conversation,
    rename_conversation,
    delete_conversation,
]
