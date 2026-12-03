"""Async SQLAlchemy session factory.

The Backend connects as a user with membership in `backend_rw`. Every
authenticated request opens a transaction, SETs the `app.current_user_id`
GUC, and runs all DB work inside that transaction. This is enforced by
the transaction middleware (`middleware/transaction.py`).

Connection pool sizing rationale (per Lambda container):
  - `pool_size=5`: warm Lambda may serve a handful of concurrent requests
    (Litestar handles ASGI concurrency; one container can interleave I/O)
  - `max_overflow=5`: short bursts above pool_size without thrashing
  - Lambda concurrency scales horizontally — when one container is full,
    AWS spawns another. We don't need huge per-container pools.
"""

from __future__ import annotations

from sqlalchemy.ext.asyncio import (
    AsyncEngine,
    AsyncSession,
    async_sessionmaker,
    create_async_engine,
)


def make_engine(database_url: str) -> AsyncEngine:
    """Build a single async engine, intended to be process-wide."""
    return create_async_engine(
        database_url,
        pool_pre_ping=True,
        pool_size=5,
        max_overflow=5,
        # Keep connections recycled before Lambda timeouts can cause idle drops.
        pool_recycle=600,
    )


def make_session_factory(engine: AsyncEngine) -> async_sessionmaker[AsyncSession]:
    return async_sessionmaker(engine, expire_on_commit=False)
