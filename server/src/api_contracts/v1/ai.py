"""AI chat ("Jeff") contracts.

The app proxies its AI chat through the backend so the model + system prompt +
API key live server-side (the key never ships in the app bundle). Stateless:
the client sends the recent conversation as ``history`` with each turn.
"""

from __future__ import annotations

from typing import Annotated, Literal

from pydantic import Field

from api_contracts.common import StrictBaseModel

_Text = Annotated[str, Field(min_length=1, max_length=4000)]


class ChatTurn(StrictBaseModel):
    """One prior turn of the conversation."""

    role: Literal["user", "model"]
    text: _Text


class ChatRequest(StrictBaseModel):
    """Body for POST /api/v1/ai/chat and POST /api/v1/ai/stream."""

    message: _Text
    history: Annotated[
        list[ChatTurn],
        Field(
            default_factory=list,
            max_length=40,
            description=(
                "Recent turns, oldest first. IGNORED when conversation_id is "
                "set — see that field."
            ),
        ),
    ]
    conversation_id: Annotated[
        str | None,
        Field(
            default=None,
            max_length=64,
            description=(
                "Continue a saved conversation (ADR 021). When set, the server "
                "reads the transcript from the database and ignores `history`. "
                "That is a security property, not an optimisation: history "
                "reaches the model as prior turns, so a client able to assert "
                "what was said earlier could put words in Jeff's mouth."
            ),
        ),
    ] = None
    save: Annotated[
        bool,
        Field(
            default=False,
            description=(
                "Start a saved conversation from this turn. Ignored when "
                "conversation_id is set (already saved). A user at the "
                "five-conversation cap still gets their answer — the `done` "
                "frame reports not_saved rather than the turn failing."
            ),
        ),
    ] = False


class ChatResponse(StrictBaseModel):
    """200 response — the assistant's reply."""

    reply: str
