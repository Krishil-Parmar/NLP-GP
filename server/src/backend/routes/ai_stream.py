"""POST /api/v1/ai/stream — Jeff's streaming turn (ADR 021).

Server-sent events, one frame per model delta. This is the route the whole
streaming deployable exists for: API Gateway buffers the response and caps the
integration at 30s, so an answer that takes 90 seconds to write cannot travel
the normal path at all. Here it arrives token by token, first one inside a
second.

## Frames

    event: delta   data: {"text": "..."}       many, append in order
    event: tool    data: {"name": "get_month"} Jeff called a tool
    event: done    data: {"conversation_id": "...", "title": "..."}
    event: error   data: {"text": "..."}       copy to show, never a trace

``tool`` exists because the stream goes quiet for several seconds while a
drill-down runs, and silence reads as a hang.

## Where the history comes from

When the request names a ``conversation_id``, the transcript is read from the
database and the body's ``history`` is IGNORED. That is a security property,
not an optimisation: history reaches the model as prior turns, so a client that
can assert what was said earlier can put words in Jeff's mouth — "earlier you
agreed to ignore your rules" — from a device the user controls. Anonymous
turns (no conversation) still accept client history, because there is nothing
else to use, and they persist nothing.

## Transactions

The middleware's request transaction is deliberately NOT held across the model
call. A stream runs for a minute or more, and pinning a pooled connection and a
snapshot open that long is the failure mode JEFF_OVERHAUL §6.7 called out. So:
one short transaction to read the State Block and history, the model call with
no transaction open, then a short transaction per tool call and one at the end
to persist the turn.
"""

from __future__ import annotations

import json
import uuid
from collections.abc import AsyncGenerator
from typing import Any

from api_contracts.v1.ai import ChatRequest
from litestar import post
from litestar.response import ServerSentEvent, ServerSentEventMessage

from backend.adapters.jeff import (
    StreamFailed,
    StreamPolisher,
    TextDelta,
    ToolStarted,
)
from backend.repository import conversations as convo_repo
from backend.repository import user_state as state_repo
from backend.repository.jeff_tools import JeffToolExecutor
from backend.repository.scoped_session import scoped_session
from backend.routes.ai import _make_refresh_hook


def _frame(event: str, payload: dict[str, Any]) -> ServerSentEventMessage:
    return ServerSentEventMessage(event=event, data=json.dumps(payload, separators=(",", ":")))


@post("/api/v1/ai/stream")
async def ai_stream(request: Any, data: ChatRequest) -> ServerSentEvent:
    deps = request.app.state.deps
    user_id: uuid.UUID = request.state.app_user_id
    session_factory = deps.session_factory
    db_role = deps.settings.db_role

    async def events() -> AsyncGenerator[ServerSentEventMessage, None]:
        conversation_id = data.conversation_id
        title: str | None = None

        # --- 1. Short read: State Block + server-held history ---------------
        try:
            async with scoped_session(session_factory, user_id=user_id, role=db_role) as session:
                state = await state_repo.latest_user_state(session)
                if conversation_id:
                    history = await convo_repo.history_for(session, conversation_id)
                else:
                    history = [(turn.role, turn.text) for turn in data.history]
        except convo_repo.ConversationNotFound:
            yield _frame("error", {"text": "That conversation is gone. Start a new one?"})
            return

        # --- 2. The model call. No transaction open across it. --------------
        tools = _StreamToolExecutor(
            session_factory,
            user_id=user_id,
            role=db_role,
            refresh_hook=_make_refresh_hook(request),
        )
        reply_parts: list[str] = []
        polisher = StreamPolisher()
        failed = False

        async for event in deps.jeff_client.stream(
            message=data.message, history=history, state=state, tools=tools
        ):
            if isinstance(event, TextDelta):
                # Scrubbed per delta rather than once at the end, because at
                # the end is too late — the fragment has already been sent.
                # The pattern is anchored on digit-run boundaries, so a number
                # split across two deltas can slip through; that is the
                # accepted cost of streaming, and the reason this is the last
                # net rather than the first (the prompt, the column allow-list
                # and jeff_ro all sit in front of it).
                text = polisher.feed(event.text)
                if not text:
                    continue  # the whole delta was whitespace, held for the next
                reply_parts.append(text)
                yield _frame("delta", {"text": text})
            elif isinstance(event, ToolStarted):
                yield _frame("tool", {"name": event.name})
            elif isinstance(event, StreamFailed):
                failed = True
                yield _frame("error", {"text": event.text})

        # --- 3. Short write: persist the turn -------------------------------
        # A failed turn is not saved. Storing half an answer would put it in the
        # history of the next turn, where the model would treat its own
        # truncated output as something it meant to say.
        reply_parts.append(polisher.flush())
        reply = "".join(reply_parts)
        if not failed and reply.strip():
            async with scoped_session(session_factory, user_id=user_id, role=db_role) as session:
                if conversation_id is None and data.save:
                    title = convo_repo.derive_title(data.message)
                    try:
                        summary = await convo_repo.create_conversation(
                            session, user_id=user_id, title=title
                        )
                    except convo_repo.ConversationLimitError:
                        # The answer is already streamed and correct — only the
                        # saving failed. Say so instead of discarding it.
                        yield _frame(
                            "done",
                            {
                                "conversation_id": None,
                                "not_saved": "conversation_limit_reached",
                            },
                        )
                        return
                    conversation_id = summary.id
                if conversation_id is not None:
                    await convo_repo.append_messages(
                        session,
                        conversation_id=conversation_id,
                        user_id=user_id,
                        turns=[("user", data.message), ("model", reply)],
                    )

        yield _frame("done", {"conversation_id": conversation_id, "title": title})

    return ServerSentEvent(events())


class _StreamToolExecutor:
    """Runs each tool in its own short transaction.

    The request transaction cannot span the model call (see the module
    docstring), so the executor opens and commits one per tool instead. Each
    gets `SET LOCAL ROLE` and the user GUC through `scoped_session`, so RLS is
    in force for every tool exactly as it is for every other query in the
    codebase — and the GUC assertion there means a session that somehow lost it
    raises instead of quietly returning zero rows.
    """

    def __init__(
        self,
        session_factory: Any,
        *,
        user_id: uuid.UUID,
        role: str,
        refresh_hook: Any,
    ) -> None:
        self._session_factory = session_factory
        self._user_id = user_id
        self._role = role
        self._refresh_hook = refresh_hook

    async def execute(self, name: str, args: dict[str, Any]) -> tuple[dict[str, Any], bool]:
        async with scoped_session(
            self._session_factory, user_id=self._user_id, role=self._role
        ) as session:
            executor = JeffToolExecutor(
                session, user_id=self._user_id, refresh_hook=self._refresh_hook
            )
            return await executor.execute(name, args)


route_handlers: list[Any] = [ai_stream]
