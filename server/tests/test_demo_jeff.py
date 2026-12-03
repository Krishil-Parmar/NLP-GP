"""Scripted Jeff and the header summary. Pure functions: no database, no Bedrock."""

from __future__ import annotations

import json
import re
from datetime import date

import pytest

from backend.adapters.demo_jeff import ScriptedJeffClient, pick_reply
from backend.adapters.jeff import TextDelta, ToolStarted
from backend.routes.jeff_summary import jeff_mode, summarize

_FIGURE = re.compile(r"```ub:figure\n([\s\S]*?)```")


@pytest.mark.parametrize(
    ("question", "kind"),
    [
        ("Why am I over budget on entertainment?", "budget"),
        ("When do I actually get to Japan?", "goal"),
        ("What's coming out before payday?", "schedule"),
        ("Did Spotify go up?", "change"),
    ],
)
def test_each_question_shape_gets_its_own_figure(question: str, kind: str) -> None:
    _, reply = pick_reply(question)
    blocks = _FIGURE.findall(reply)
    assert len(blocks) == 1
    assert json.loads(blocks[0])["kind"] == kind


def test_reply_opens_on_the_verdict_before_the_figure() -> None:
    for question in ["Why am I over budget on entertainment?", "Did Spotify go up?"]:
        _, reply = pick_reply(question)
        first_line, rest = reply.split("\n", 1)
        assert first_line.endswith(".")
        assert first_line.count(". ") == 0  # one sentence, so it all fits on the figure
        assert rest.startswith("```ub:figure")


def test_unknown_question_gets_a_plain_reply() -> None:
    _, reply = pick_reply("hello")
    assert "ub:figure" not in reply


async def test_stream_announces_a_tool_then_streams_the_whole_reply() -> None:
    client = ScriptedJeffClient(delay=0, think=0)
    events = [
        e async for e in client.stream(message="Did Spotify go up?", history=[], state=None)
    ]
    assert isinstance(events[0], ToolStarted)
    text = "".join(e.text for e in events[1:] if isinstance(e, TextDelta))
    assert text == pick_reply("Did Spotify go up?")[1]


def test_summary_reads_the_state_block() -> None:
    state = {
        "u": {"name": "Sam", "next_pay": "2026-12-10"},
        "sts": {"today": "580.59", "days_left": 7},
    }
    assert summarize(state, today=date(2026, 12, 3)) == {
        "display_name": "Sam",
        "safe_to_spend": "580.59",
        "next_pay_date": "2026-12-10",
        "days_to_payday": 7,
    }


def test_summary_without_a_state_block_is_all_none() -> None:
    assert summarize(None, today=date(2026, 12, 3)) == {
        "display_name": None,
        "safe_to_spend": None,
        "next_pay_date": None,
        "days_to_payday": None,
    }


@pytest.mark.parametrize(
    ("model_id", "mode"), [("", "off"), (None, "off"), ("demo", "demo"), ("au.x", "live")]
)
def test_jeff_mode(model_id: str | None, mode: str) -> None:
    assert jeff_mode(model_id) == mode
