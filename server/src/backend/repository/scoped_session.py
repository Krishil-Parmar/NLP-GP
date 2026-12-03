"""Short, RLS-scoped sessions for work that cannot ride the request transaction.

Every authenticated request normally runs inside one transaction that
`TransactionMiddleware` opens, binds the user GUC on, and commits when the
handler returns (ADR 005). That is the right shape for a request that takes
milliseconds.

It is the wrong shape for a streaming chat turn. That runs for a minute or
more, and holding a pooled connection plus a transaction snapshot open across
it means one chatting user occupies a connection for the whole answer, and
every row the tools read is frozen at the moment the turn began.
`docs/JEFF_OVERHAUL.md` §6.7 called this out and prescribed the fix: tools run
in short per-call transactions.

So the streaming route opens one of these to read the State Block, closes it,
calls the model with nothing open, opens one per tool call, and opens one more
to persist the turn.

## The GUC assertion

The last thing this does before yielding is read `app.current_user_id` back and
refuse if it is empty.

That is not defensive padding. Under FORCE ROW LEVEL SECURITY a missing GUC
does not raise — every policy evaluates `user_id = NULL`, which is NULL, which
is not true, so every query returns **zero rows** and every insert is rejected.
`docs/compliance/inherited-invariants.md` §1 records this as a trap that has
already shipped once here: a dedup check "worked" for a while while seeing
nothing at all.

For Jeff the failure would be worse than invisible, it would be articulate. The
State Block read returns nothing, the tools return nothing, and the model —
correctly following its grounding rules — tells the user it cannot see their
data and helpfully offers to get them set up. To the user that is not an
outage. It is Jeff cheerfully forgetting they have a bank account.
"""

from __future__ import annotations

import uuid
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager

from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker


class SessionScopeError(RuntimeError):
    """The session could not be bound to a user — fail loudly rather than
    silently seeing nothing."""


@asynccontextmanager
async def scoped_session(
    session_factory: async_sessionmaker[AsyncSession],
    *,
    user_id: uuid.UUID,
    role: str | None = None,
) -> AsyncIterator[AsyncSession]:
    """One transaction, run as `role`, scoped to `user_id`. Commits on exit.

    Demo adaptation: `role` is optional. In Velm it is always set (`backend_rw`
    or `jeff_ro`); the standalone demo database has no per-service roles, so
    `None` skips `SET LOCAL ROLE` and the session runs as the connecting user.

    `user_id` is the internal `app.users.id` the middleware already resolved —
    NOT the Supabase `sub`. Passing the wrong one binds RLS to an id that owns
    no rows, which lands in exactly the silent-zero-rows state described above.
    """
    if role is not None and not role.isidentifier():
        # SET LOCAL ROLE takes no placeholder, so the value is interpolated.
        # It comes from a Literal-typed setting and never from a request, but
        # "role name reaches a SQL string" earns one line of paranoia.
        raise SessionScopeError(f"refusing to SET LOCAL ROLE to {role!r}")

    async with session_factory() as session, session.begin():
        if role is not None:
            await session.execute(text(f"SET LOCAL ROLE {role}"))
        await session.execute(
            text("SELECT set_config('app.current_user_id', :uid, true)"),
            {"uid": str(user_id)},
        )
        bound = (
            await session.execute(text("SELECT current_setting('app.current_user_id', true)"))
        ).scalar_one_or_none()
        if not bound:
            raise SessionScopeError(
                "app.current_user_id is unset — under FORCE RLS this session would "
                "silently see zero rows instead of failing"
            )
        yield session
