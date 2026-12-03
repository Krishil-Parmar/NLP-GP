"""The demo app's wiring, end to end over HTTP, with Bedrock switched off.

`jeff_model_id=""` selects `DisabledJeffClient`, so the streaming route runs
its real State Block read, SSE framing and persistence path and only the model
is replaced by the canned "sleeping" reply.
"""

from __future__ import annotations

import json

import pytest
from litestar.testing import AsyncTestClient

from backend.app import create_app
from backend.config import Settings

pytestmark = pytest.mark.asyncio(loop_scope="session")


def _frames(body: str) -> list[tuple[str, dict]]:
    frames, event = [], None
    for line in body.splitlines():
        if line.startswith("event:"):
            event = line[6:].strip()
        elif line.startswith("data:"):
            frames.append((event, json.loads(line[5:].strip())))
    return frames


async def test_health(seeded: Settings) -> None:
    async with AsyncTestClient(app=create_app(seeded)) as client:
        assert (await client.get("/health")).json() == {"status": "ok"}


async def test_stream_turn_frames_and_saves(seeded: Settings) -> None:
    async with AsyncTestClient(app=create_app(seeded)) as client:
        res = await client.post(
            "/api/v1/ai/stream", json={"message": "hey jeff", "history": [], "save": True}
        )
        frames = _frames(res.text)
        assert [e for e, _ in frames if e == "delta"], frames
        event, done = frames[-1]
        assert event == "done" and done["conversation_id"]

        detail = (await client.get(f"/api/v1/ai/conversations/{done['conversation_id']}")).json()
        assert [m["role"] for m in detail["messages"]] == ["user", "model"]


async def test_conversation_crud(seeded: Settings) -> None:
    async with AsyncTestClient(app=create_app(seeded)) as client:
        created = (await client.post("/api/v1/ai/conversations", json={"title": "Budget"})).json()
        cid = created["id"]
        renamed = await client.patch(f"/api/v1/ai/conversations/{cid}", json={"title": "Renamed"})
        assert renamed.json()["title"] == "Renamed"
        listed = (await client.get("/api/v1/ai/conversations")).json()
        assert cid in [c["id"] for c in listed["conversations"]]
        assert (await client.delete(f"/api/v1/ai/conversations/{cid}")).status_code == 204
        missing = await client.get(f"/api/v1/ai/conversations/{cid}")
        assert missing.status_code == 404


async def test_insights_come_from_the_seeded_data(seeded: Settings) -> None:
    async with AsyncTestClient(app=create_app(seeded)) as client:
        insights = (await client.get("/api/v1/jeff/insights")).json()["insights"]
    types = {i["type"] for i in insights}
    # Planted in the persona: the concert tips ENTERTAINMENT over, and Spotify
    # rose two months ago.
    assert {"over", "sub_creep"} <= types
    over = next(i for i in insights if i["type"] == "over")
    assert over["payload"]["cat"] == "ENTERTAINMENT"


async def test_cors_allows_local_origins_only(seeded: Settings) -> None:
    async with AsyncTestClient(app=create_app(seeded)) as client:
        ok = await client.options(
            "/api/v1/ai/stream",
            headers={"Origin": "http://localhost:5173", "Access-Control-Request-Method": "POST"},
        )
        assert ok.headers.get("access-control-allow-origin") == "http://localhost:5173"
        foreign = await client.options(
            "/api/v1/ai/stream",
            headers={"Origin": "https://example.com", "Access-Control-Request-Method": "POST"},
        )
        assert "access-control-allow-origin" not in foreign.headers
