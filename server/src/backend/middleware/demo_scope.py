"""DemoScopeMiddleware: stands in for Velm's Auth + Transaction middleware pair.

In Velm, ``AuthMiddleware`` validates a Supabase JWT, and
``TransactionMiddleware`` resolves the internal user id, opens the request
transaction, binds the RLS GUC and puts the session on ``scope["state"]``.

The demo has no login and one user, so this middleware:

  1. sets ``state.app_user_id`` to the fixed demo user, and
  2. for every route except the streaming turn, opens one transaction (bound
     to that user, via the same ``scoped_session`` helper the streaming route
     uses) and exposes it as ``state.db_session``. It commits when the
     handler returns.

The streaming turn is excluded on purpose: it opens its own short
transactions per step (ADR 021 §1), and holding one open across a minute-long
answer is exactly what that design avoids.
"""

from __future__ import annotations

import uuid

from litestar.middleware import ASGIMiddleware
from litestar.types import ASGIApp, Receive, Scope, Send
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from backend.repository.scoped_session import scoped_session

_NO_TRANSACTION_PATHS = frozenset({"/api/v1/ai/stream"})


class DemoScopeMiddleware(ASGIMiddleware):
    exclude_path_pattern: str | tuple[str, ...] | None = ("^/health$",)

    def __init__(
        self,
        session_factory: async_sessionmaker[AsyncSession],
        *,
        user_id: uuid.UUID,
        db_role: str | None = None,
    ) -> None:
        self._session_factory = session_factory
        self._user_id = user_id
        self._db_role = db_role

    async def handle(self, scope: Scope, receive: Receive, send: Send, next_app: ASGIApp) -> None:
        state = scope.setdefault("state", {})
        state["app_user_id"] = self._user_id  # type: ignore[index]
        state["request_id"] = str(uuid.uuid4())  # type: ignore[index]

        if scope.get("path") in _NO_TRANSACTION_PATHS:
            await next_app(scope, receive, send)
            return

        async with scoped_session(
            self._session_factory, user_id=self._user_id, role=self._db_role
        ) as session:
            state["db_session"] = session  # type: ignore[index]
            await next_app(scope, receive, send)
