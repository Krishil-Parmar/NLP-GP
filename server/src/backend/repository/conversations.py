"""Saved-conversation reads and writes (ADR 021, migration 0021).

Every query here relies on RLS for user scoping rather than adding
``WHERE user_id = ...`` by hand — the same contract the rest of the backend
runs on (ADR 005). The transaction middleware has already bound
``app.current_user_id``, and ``app.conversations`` / ``app.conversation_messages``
are FORCE-RLS'd owner-only, so a forgotten filter returns nothing rather than
someone else's transcript.

The one place that ISN'T left to RLS is writes: `user_id` is passed explicitly
because the column is NOT NULL and the policy's WITH CHECK has to have
something to check.
"""

from __future__ import annotations

import uuid

from api_contracts.v1.conversations import (
    MAX_CONVERSATIONS,
    ConversationDetail,
    ConversationMessage,
    ConversationSummary,
)
from db_schema.models.app import Conversation, ConversationMessage as MessageRow
from sqlalchemy import delete, func, select, update
from sqlalchemy.ext.asyncio import AsyncSession

# What a derived title is allowed to be. Long enough to recognise the
# conversation, short enough for a sidebar row at the narrowest breakpoint.
_TITLE_CHARS = 60


class ConversationLimitError(Exception):
    """Raised when a user at the cap tries to create another."""


class ConversationNotFound(Exception):
    """No such conversation for this user.

    RLS makes "belongs to someone else" and "does not exist" indistinguishable
    here, which is the correct answer to give either way: confirming that an id
    exists but belongs to another account is itself a leak.
    """


def derive_title(first_message: str) -> str:
    """Name a conversation after what the user opened with.

    Truncates on a word boundary where it can. Beats "New chat" for finding a
    conversation later, and beats asking the model for a title — that would be
    a whole extra inference before the user sees a single token of the answer
    they actually asked for.
    """
    cleaned = " ".join(first_message.split())
    if not cleaned:
        return "New chat"
    if len(cleaned) <= _TITLE_CHARS:
        return cleaned
    clipped = cleaned[:_TITLE_CHARS]
    spaced = clipped.rsplit(" ", 1)[0]
    # Only prefer the word boundary if it kept most of the width — otherwise a
    # single very long token would leave a two-character title.
    return (spaced if len(spaced) >= _TITLE_CHARS // 2 else clipped).rstrip() + "…"


async def list_conversations(session: AsyncSession) -> list[ConversationSummary]:
    """Most recently touched first — the order a sidebar wants."""
    counts = (
        select(MessageRow.conversation_id, func.count().label("n"))
        .group_by(MessageRow.conversation_id)
        .subquery()
    )
    rows = (
        await session.execute(
            select(
                Conversation.id,
                Conversation.title,
                Conversation.created_at,
                Conversation.updated_at,
                func.coalesce(counts.c.n, 0),
            )
            .join(counts, counts.c.conversation_id == Conversation.id, isouter=True)
            .order_by(Conversation.updated_at.desc())
        )
    ).all()
    return [
        ConversationSummary(
            id=str(row[0]),
            title=row[1],
            created_at=row[2],
            updated_at=row[3],
            message_count=row[4],
        )
        for row in rows
    ]


async def create_conversation(
    session: AsyncSession, *, user_id: uuid.UUID, title: str
) -> ConversationSummary:
    """Create one, or refuse because the user is at the cap.

    The count is taken inside the request transaction, so two racing creates
    cannot both see four. Worst case under contention is a spurious 409, which
    is the right direction to fail.
    """
    existing = (await session.execute(select(func.count()).select_from(Conversation))).scalar_one()
    if existing >= MAX_CONVERSATIONS:
        raise ConversationLimitError

    row = Conversation(user_id=user_id, title=title)
    session.add(row)
    await session.flush()
    return ConversationSummary(
        id=str(row.id),
        title=row.title,
        created_at=row.created_at,
        updated_at=row.updated_at,
        message_count=0,
    )


async def get_conversation(session: AsyncSession, conversation_id: str) -> ConversationDetail:
    convo = await _load(session, conversation_id)
    rows = (
        await session.execute(
            select(MessageRow.id, MessageRow.role, MessageRow.text, MessageRow.created_at)
            .where(MessageRow.conversation_id == convo.id)
            .order_by(MessageRow.seq)
        )
    ).all()
    return ConversationDetail(
        id=str(convo.id),
        title=convo.title,
        created_at=convo.created_at,
        updated_at=convo.updated_at,
        messages=[
            ConversationMessage(id=str(r[0]), role=r[1], text=r[2], created_at=r[3]) for r in rows
        ],
    )


async def history_for(session: AsyncSession, conversation_id: str) -> list[tuple[str, str]]:
    """The transcript in the adapter's ``(role, text)`` shape.

    Ordered by ``seq``, never ``created_at``. A user turn and the model's reply
    are written in the same transaction and Postgres' ``now()`` is
    transaction-stable, so they carry an identical timestamp — ordering on it
    put the answer before the question, and that transcript then goes back to
    the model as its own prior turns.
    """
    rows = (
        await session.execute(
            select(MessageRow.role, MessageRow.text)
            .where(MessageRow.conversation_id == _as_uuid(conversation_id))
            .order_by(MessageRow.seq)
        )
    ).all()
    return [(role, text) for role, text in rows]


async def append_messages(
    session: AsyncSession,
    *,
    conversation_id: str,
    user_id: uuid.UUID,
    turns: list[tuple[str, str]],
) -> None:
    """Append turns and bump the conversation's ``updated_at``.

    The bump is what keeps the sidebar ordered by recency; without it a
    conversation sinks the moment it is created and never resurfaces no matter
    how much is said in it.
    """
    convo_uuid = _as_uuid(conversation_id)
    session.add_all(
        [
            MessageRow(conversation_id=convo_uuid, user_id=user_id, role=role, text=text)
            for role, text in turns
        ]
    )
    await session.execute(
        update(Conversation).where(Conversation.id == convo_uuid).values(updated_at=func.now())
    )


async def rename_conversation(
    session: AsyncSession, *, conversation_id: str, title: str
) -> ConversationSummary:
    convo = await _load(session, conversation_id)
    convo.title = title
    await session.flush()
    # `updated_at` carries `onupdate=func.now()`, so the database computes it
    # and SQLAlchemy marks the attribute expired after the flush. Reading it
    # then triggers a lazy refresh, which under asyncio is not a slow query —
    # it is a `MissingGreenlet` and a 500. Inserts get away without this
    # because SQLAlchemy uses RETURNING for them on Postgres; updates do not.
    await session.refresh(convo)
    count = (
        await session.execute(
            select(func.count())
            .select_from(MessageRow)
            .where(MessageRow.conversation_id == convo.id)
        )
    ).scalar_one()
    return ConversationSummary(
        id=str(convo.id),
        title=convo.title,
        created_at=convo.created_at,
        updated_at=convo.updated_at,
        message_count=count,
    )


async def delete_conversation(session: AsyncSession, conversation_id: str) -> None:
    """Messages go with it via ON DELETE CASCADE on the FK."""
    await _load(session, conversation_id)  # 404 rather than a silent no-op
    await session.execute(delete(Conversation).where(Conversation.id == _as_uuid(conversation_id)))


async def _load(session: AsyncSession, conversation_id: str) -> Conversation:
    convo = (
        await session.execute(
            select(Conversation).where(Conversation.id == _as_uuid(conversation_id))
        )
    ).scalar_one_or_none()
    if convo is None:
        raise ConversationNotFound
    return convo


def _as_uuid(value: str) -> uuid.UUID:
    """A malformed id is a not-found, not a 500.

    Postgres raises on an invalid uuid cast, and letting that reach the handler
    turns a typo in a URL into an error-envelope with a request id somebody has
    to go and look up.
    """
    try:
        return uuid.UUID(value)
    except (ValueError, AttributeError, TypeError) as exc:
        raise ConversationNotFound from exc
