"""Scripted Jeff for working on the UI without calling Bedrock.

Selected with ``JEFF_MODEL_ID=demo``. It never touches the network: a question
is matched to one of a few canned replies by keyword, and the reply is streamed
in small chunks with a tool event first, so the screen goes through the same
states as a real turn (tool line, streaming text, a ub:figure block closing
mid-stream).

The replies are written the way the prompt asks the real Jeff to write them:
verdict sentence first, then at most one ub:figure, then the body. The numbers
are the seeded demo persona's. The web app labels every reply from this client
as a demo reply, so none of them can pass for a real answer.
"""

from __future__ import annotations

import asyncio
import re
from collections.abc import AsyncIterator
from typing import Any

from backend.adapters.jeff import History, StreamEvent, TextDelta, ToolExecutor, ToolStarted

_REPLIES: dict[str, tuple[str, str]] = {
    "budget": (
        "get_transactions",
        "One concert did it.\n"
        "```ub:figure\n"
        '{"kind":"budget","title":"Entertainment, December","cap":150,'
        '"items":[{"label":"Ticketek, 1 Dec","value":189.90},'
        '{"label":"Apple iCloud, 2 Dec","value":4.49}]}\n'
        "```\n"
        "Ticketek took $189.90 on the 1st, which blew the whole $150.00 "
        "entertainment budget on day one, by itself. iCloud's $4.49 on the 2nd "
        "tipped you to $194.39, so you're $44.39 over with 28 days of December "
        "still to go.\n\n"
        "The bigger problem is what's still coming. Netflix takes $18.99 on "
        "the 7th, and that lands in entertainment too, so you'll be $63.38 over "
        "before you've done anything else fun.\n\n"
        "Here's the move: treat entertainment as closed for December. Anything "
        "else that's fun this month comes out of your $580.59 safe to spend, "
        "and it's not a crisis, it's just already spent.\n\n"
        "Was the gig at least good?",
    ),
    "goal": (
        "get_goals",
        "Tokyo is calling.\n"
        "```ub:figure\n"
        '{"kind":"goal","title":"Japan trip","saved":3450,"target":6000,'
        '"start":"2026-12","eta":"2027-08","deadline":"2027-09"}\n'
        "```\n"
        "You're at $3,450 of $6,000, so 58% of the way there with $2,550 to go. "
        "At about $320 a month you land it in August 2027, a full month before "
        "your September target.\n\n"
        "That month of slack is worth protecting. Skip one $320 deposit and "
        "you're arriving right on the deadline with nothing spare for flights "
        "that went up or a ryokan you didn't plan for.\n\n"
        "The move: keep the $320 automatic on payday, before you can spend it. "
        "If you want to get there sooner, an extra $50 a month brings it "
        "forward to July.\n\n"
        "Ramen budget: secured.",
    ),
    "schedule": (
        "get_recurring",
        "Four bills, all covered.\n"
        "```ub:figure\n"
        '{"kind":"schedule","title":"To payday","start":"2026-12-03",'
        '"end":"2026-12-10","end_label":"Payday","items":['
        '{"date":"2026-12-03","label":"Bupa","value":186.40},'
        '{"date":"2026-12-05","label":"Aussie Broadband","value":89.00},'
        '{"date":"2026-12-07","label":"Netflix","value":18.99},'
        '{"date":"2026-12-09","label":"NRMA","value":112.50}]}\n'
        "```\n"
        "$406.89 leaves before Thursday's pay. Bupa takes the biggest bite, "
        "$186.40, and it's coming out today. Aussie Broadband's $89.00 follows "
        "on Saturday, Netflix's $18.99 on Monday, and NRMA's $112.50 lands on "
        "Wednesday, the day before payday.\n\n"
        "None of that is a surprise to your numbers. Your $580.59 safe to spend "
        "already has every one of them taken out, so that's real money you can "
        "use, about $82 a day until Thursday.\n\n"
        "The only one worth a second look is NRMA. Paying it yearly instead of "
        "monthly usually comes out cheaper, if you've got the cash in a "
        "future month.",
    ),
    "change": (
        "get_recurring",
        "Spotify went up two bucks.\n"
        "```ub:figure\n"
        '{"kind":"change","title":"Spotify, per month",'
        '"before":{"label":"Before","value":13.99},'
        '"after":{"label":"Now","value":15.99},"note":"$24.34 more a year"}\n'
        "```\n"
        "It went from $13.99 to $15.99 a month. That's $24.34 more a year for "
        "the exact same playlists.\n\n"
        "On its own that's small. The thing to watch is that subscriptions "
        "creep quietly: nobody asks you, the price just changes, and a few of "
        "these a year add up to a real bill.\n\n"
        "Your move is one question: do you use it most days? If yes, keep it "
        "and stop thinking about it. If it's mostly background noise, a "
        "family or duo plan split with someone, or a month off, gets the "
        "money back fast.",
    ),
    "fallback": (
        "get_month",
        "You've got $580.59 to play with until Thursday.\n"
        "That's seven days to payday, so about $82 a day, and your bills "
        "between now and then are already taken out of it.\n\n"
        "This is a demo reply, so I only know a few tricks right now. Ask me "
        "why you're over on entertainment, when you'll get to Japan, what's "
        "coming out before payday, or whether Spotify went up, and I'll draw "
        "you the answer.",
    ),
}

_ROUTES: list[tuple[re.Pattern[str], str]] = [
    (re.compile(r"japan|tokyo|trip|goal|sav", re.I), "goal"),
    (re.compile(r"spotify|subscri|went up|go up|price|increase", re.I), "change"),
    (re.compile(r"bill|due|coming out|before payday|bupa|this week", re.I), "schedule"),
    (re.compile(r"over|budget|entertainment|concert|why", re.I), "budget"),
]


def pick_reply(message: str) -> tuple[str, str]:
    """The (tool name, reply text) a question gets. Exposed for tests."""
    for pattern, key in _ROUTES:
        if pattern.search(message):
            return _REPLIES[key]
    return _REPLIES["fallback"]


class ScriptedJeffClient:
    """Canned, keyword-routed replies. No network, no model."""

    def __init__(self, *, chunk: int = 12, delay: float = 0.03, think: float = 0.6) -> None:
        self._chunk = chunk
        self._delay = delay
        self._think = think

    async def chat(
        self,
        *,
        message: str,
        history: History,
        state: dict[str, Any] | None,
        tools: ToolExecutor | None = None,
    ) -> str:
        return pick_reply(message)[1]

    async def stream(
        self,
        *,
        message: str,
        history: History,
        state: dict[str, Any] | None,
        tools: ToolExecutor | None = None,
    ) -> AsyncIterator[StreamEvent]:
        tool, reply = pick_reply(message)
        yield ToolStarted(tool)
        await asyncio.sleep(self._think)
        for i in range(0, len(reply), self._chunk):
            yield TextDelta(reply[i : i + self._chunk])
            await asyncio.sleep(self._delay)
