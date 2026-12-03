"""DI container, attached to ``app.state.deps`` exactly as in Velm.

Routes reach ``deps.settings``, ``deps.session_factory`` and ``deps.jeff_client``,
the same three attributes they use in Velm's ``Deps``. Everything else Velm's
container holds (audit logger, SQS, Consent Manager, JWT validator, market
data) has no counterpart here.
"""

from __future__ import annotations

from dataclasses import dataclass

from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from backend.adapters.jeff import JeffClient
from backend.config import Settings


@dataclass(frozen=True)
class Deps:
    settings: Settings
    session_factory: async_sessionmaker[AsyncSession]
    jeff_client: JeffClient
