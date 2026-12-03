"""POST /api/v1/ai/chat — the "Jeff" AI chat (docs/JEFF_OVERHAUL.md).

Copied from Velm-Main; only ``_make_refresh_hook`` is adapted for the demo
(no Consent Manager or SQS). The buffered route itself is unchanged. The web
client uses the streaming route (``ai_stream.py``); this one is handy for curl.

The model + system prompt live server-side; auth to Bedrock is IAM (no key in
the app bundle, no key at all). Stateless conversation: the client sends
recent turns as ``history``. Grounding: the handler reads the user's State
Block (``app.user_state``, built by the sts-engine pipeline) inside the
request transaction the middleware opened, and hands the model the tool belt
(``repository/jeff_tools.py``) bound to the same RLS-scoped session —
read-only drill-downs plus ``save_fact`` (consent-confirmed profile memory)
and ``refresh_data`` (freshness-gated Basiq refresh via the hook below). All
of it is audit-logged by the AuditMiddleware like every data access; message
content itself is never audit-logged (no PII in the audit log).
"""

from __future__ import annotations

import uuid
from typing import Any

from api_contracts.v1.ai import ChatRequest, ChatResponse
from litestar import post

from backend.repository import user_state as state_repo
from backend.repository.jeff_tools import JeffToolExecutor


def _make_refresh_hook(request: Any) -> Any:
    """Demo adaptation of Velm's refresh hook.

    In Velm this asks the Consent Manager for the user's active bank consent
    and enqueues a ``refresh_transactions`` job on SQS. The demo has no bank
    connection, so "refresh" re-runs the local pipeline instead: re-derive the
    monthly rollups and safe-to-spend from ``app.transactions`` and rebuild the
    State Block. Same contract as the original: returns a job id.
    """

    async def _refresh() -> str:
        from backend.demo.pipeline import rebuild_derived

        deps = request.app.state.deps
        await rebuild_derived(deps.session_factory, request.state.app_user_id)
        return f"demo-rebuild-{uuid.uuid4().hex[:8]}"

    return _refresh


@post("/api/v1/ai/chat")
async def ai_chat(request: Any, data: ChatRequest) -> ChatResponse:
    deps = request.app.state.deps
    session = request.state.db_session
    state = await state_repo.latest_user_state(session)
    history = [(turn.role, turn.text) for turn in data.history]
    reply = await deps.jeff_client.chat(
        message=data.message,
        history=history,
        state=state,
        tools=JeffToolExecutor(
            session,
            user_id=request.state.app_user_id,
            refresh_hook=_make_refresh_hook(request),
        ),
    )
    return ChatResponse(reply=reply)


route_handlers: list[Any] = [ai_chat]
