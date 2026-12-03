"""Tests run against their own database (``jeff_test``) in the demo Postgres
container, rebuilt from the persona once per session, so they never touch the
data a running demo is using. Requires ``docker compose up -d``."""

from __future__ import annotations

from collections.abc import AsyncIterator

import asyncpg
import pytest
import pytest_asyncio
from sqlalchemy.engine import make_url

from backend.adapters.db import make_engine, make_session_factory
from backend.config import Settings
from backend.demo.persona import build_persona
from backend.demo.pipeline import rebuild_derived
from backend.demo.seed import create_schema, load_persona

TEST_DB = "jeff_test"


def _settings() -> Settings:
    url = make_url(Settings().database_url).set(database=TEST_DB)
    # jeff_model_id="" → DisabledJeffClient: the tests never call Bedrock.
    return Settings(database_url=url.render_as_string(hide_password=False), jeff_model_id="")


@pytest.fixture(scope="session")
def settings() -> Settings:
    return _settings()


@pytest_asyncio.fixture(scope="session", loop_scope="session")
async def seeded(settings: Settings) -> AsyncIterator[Settings]:
    admin_url = make_url(settings.database_url).set(drivername="postgresql", database="postgres")
    try:
        conn = await asyncpg.connect(admin_url.render_as_string(hide_password=False))
    except OSError as exc:  # pragma: no cover - environment guard
        pytest.skip(f"demo Postgres is not running ({exc}); run `docker compose up -d`")
    try:
        exists = await conn.fetchval("SELECT 1 FROM pg_database WHERE datname = $1", TEST_DB)
        if not exists:
            await conn.execute(f"CREATE DATABASE {TEST_DB}")
    finally:
        await conn.close()

    engine = make_engine(settings.database_url)
    await create_schema(engine)
    await load_persona(engine, settings.demo_user_id, build_persona())
    await rebuild_derived(make_session_factory(engine), settings.demo_user_id)
    await engine.dispose()
    yield settings
