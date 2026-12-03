"""Saved Jeff conversations (ADR 021, migration 0021).

Chat was stateless until now: the client held the transcript in memory and
posted the last 20 turns with every request. That works for one device and one
session, and fails everything else — a conversation started on the phone is
invisible on the iPad, and a reinstall loses it.

Moving the transcript server-side also moves the *authority* for it. When a
request names a ``conversation_id``, the history comes from the database, not
from the body: a client can no longer assert what was said earlier in a
conversation it claims to be continuing. That closes a real hole, because the
history reaches the model as prior turns, and a fabricated one is a
prompt-injection surface the user's own device controls.

## The five-conversation cap

Enforced server-side, and it does **not** silently evict. Creating a sixth
answers ``409 conversation_limit_reached`` carrying the existing five, and the
client asks the user which to replace.

Auto-deleting the oldest is the obvious implementation and the wrong one. These
are transcripts about someone's mortgage, their debts, and what they are
worried about — deleting one to make room for "hey Jeff" is data loss the user
never agreed to and would not find out about until they went looking.
"""

from __future__ import annotations

from datetime import datetime
from typing import Annotated, Literal

from pydantic import Field

from api_contracts.common import StrictBaseModel

# Long enough for a real sentence's worth of title, short enough that a title
# is a title. The server derives one from the opening message; the user can
# rename it.
_Title = Annotated[str, Field(min_length=1, max_length=120)]

#: The most conversations one user may keep. Change here and the route, the
#: 409 body and the client's copy all follow.
MAX_CONVERSATIONS = 5


class ConversationSummary(StrictBaseModel):
    """One row of the conversation list. No message bodies — the list renders
    from this, and pulling every transcript to draw a sidebar would be a lot of
    personal information moved for a label."""

    id: str
    title: _Title
    created_at: datetime
    updated_at: datetime
    message_count: int


class ConversationMessage(StrictBaseModel):
    """One stored turn.

    ``role`` uses the v1 wire vocabulary (``user`` | ``model``) rather than
    Bedrock's (``user`` | ``assistant``), matching ``ChatTurn`` in ``ai.py`` so
    the shipped app, the stored transcript and the adapter all agree.
    """

    id: str
    role: Literal["user", "model"]
    text: str
    created_at: datetime


class ConversationDetail(StrictBaseModel):
    """A conversation and its full transcript."""

    id: str
    title: _Title
    created_at: datetime
    updated_at: datetime
    messages: list[ConversationMessage]


class ListConversationsResponse(StrictBaseModel):
    conversations: list[ConversationSummary]
    #: Echoed so the client renders "3 of 5" without hardcoding the limit.
    max_conversations: int = MAX_CONVERSATIONS


class CreateConversationRequest(StrictBaseModel):
    """Title is optional: the server derives one from the first message when
    the client has nothing better, which is the common case."""

    title: _Title | None = None


class RenameConversationRequest(StrictBaseModel):
    title: _Title


class ConversationLimitReached(StrictBaseModel):
    """409 body. Carries the existing conversations so the client can offer the
    replace-which choice immediately instead of making a second round trip to
    find out what the user already has."""

    error: Literal["conversation_limit_reached"] = "conversation_limit_reached"
    message: str
    max_conversations: int = MAX_CONVERSATIONS
    conversations: list[ConversationSummary]
