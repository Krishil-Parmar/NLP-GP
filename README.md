# Jeff: an AI money assistant grounded in your own data

Jeff is a conversational assistant that answers questions about a user's own
money: why a budget went over, when a savings goal will land, what is due
before payday. In-app chatbots usually can't do this, for three reasons:

- they have no personal context (transactions, budgets, bills, goals);
- they have no safe way to get it;
- they have no tools to calculate or project with it.

Jeff runs on Claude Sonnet 4.6 (Amazon Bedrock). Two things carry the answer:

- **Grounding:** every turn includes a compact JSON snapshot of the user's
  finances, the State Block.
- **Tool use:** twelve read-only lookups and calculators Jeff can call when
  the snapshot isn't enough.

The app then draws Jeff's one-line verdict on a figure built for the shape of
the question.

Everything runs locally against one synthetic user, so there is no login.

```
 Flutter web (localhost:5173)       Litestar API (127.0.0.1:8000)              Amazon Bedrock
 ┌─────────────────────────┐  SSE  ┌──────────────────────────────────┐ Converse ┌───────────────────┐
 │ Chat screen, figures,   │ ────▶ │ /api/v1/ai/stream   (one turn)   │ ───────▶ │ Claude Sonnet 4.6 │
 │ saved chats, insights   │ ◀──── │ /api/v1/ai/conversations (CRUD)  │ ◀─────── │ (system prompt +  │
 └─────────────────────────┘       │ /api/v1/jeff/insights, /summary  │  tools   │  12 tool specs)   │
                                   └────────────────┬─────────────────┘          └───────────────────┘
                                                    │ SQLAlchemy (asyncpg)
                                         Postgres 16 in Docker (port 5436)
```

## Run it

Prerequisites: Docker, [uv](https://docs.astral.sh/uv/), Flutter 3.41, and AWS
credentials that can invoke `au.anthropic.claude-sonnet-4-6` in `ap-southeast-2`.

```bash
make db                                # Postgres in Docker
make seed                              # schema + six months of synthetic data
AWS_PROFILE=<your-profile> make api    # terminal 1: the API, real Jeff on Bedrock
make web                               # terminal 2: the chat in Chrome
```

You can put `AWS_PROFILE=<your-profile>` in `server/.env` instead (copy
`server/.env.example`).

- **`make web-release`** serves a compiled release bundle. It loads much
  faster than the debug session, which suits a live demo.
- **No AWS access?** Run `make api-demo` instead of `make api`. Jeff then
  gives scripted replies to the four example questions below, with their
  figures, and makes no network calls. Other questions get a short reply
  pointing to those four. The rest of the app works normally.
- **Re-seed before a demo.** The data is generated relative to today, so a
  fresh `make seed` keeps "this month", payday and upcoming bills current.
  Seeding also deletes saved chats.

## How Jeff answers a question

1. **Context.** The API reads the user's State Block: safe-to-spend, spending
   by category against budget, upcoming bills, subscription price changes,
   goals and the top insight. It sends this to Claude with:
   - the system prompt;
   - the conversation history, read from the database, never taken from the
     client;
   - the twelve tool definitions.
2. **Tool use.** If the State Block doesn't answer the question, Claude stops
   with `stopReason: "tool_use"` and names a tool and its arguments, for
   example `get_transactions {month: "2026-12", category: "ENTERTAINMENT"}`.
   The server runs the matching pre-written, parameterized query and returns
   the rows as a `toolResult`. Claude never writes SQL. It can chain up to 8
   rounds, with adaptive extended thinking between them.
3. **Generation.** Claude writes the reply under the prompt's rules:
   - The verdict comes first.
   - Every dollar figure must come from the State Block or a tool result.
   - Length has two gears: 80–140 words for a quick lookup, up to ~900
     structured words for an investigation.
4. **Structured output.** Visuals are small JSON blocks inside the text, and
   the app renders them:
   - `ub:table` and `ub:chart` for generic breakdowns and trends;
   - `ub:figure` for four question shapes:

   | Question | Figure |
   |---|---|
   | Why am I over budget on X? | Spend bar crossing the budget line, overflow hatched |
   | When will I reach my goal? | Month timeline with projected arrival and target |
   | What's due before payday? | Day-by-day strip of bills, payday marked |
   | Did X go up? | Before and after bars, the rise hatched |

5. **Streaming.** The reply streams over server-sent events, token by token,
   with a `tool` event while a lookup runs. On the way out, a filter removes
   anything shaped like an account number and fixes typography the prompt
   forbids.

The tools, all in `server/src/backend/repository/jeff_tools.py`:

| Group | Tools |
|---|---|
| Look up | `get_month`, `get_transactions`, `get_cashflow`, `get_recurring`, `get_goals` |
| Compare | `compare_periods`, `get_trend` |
| Calculate | `project_cashflow`, `simulate_plan`, `simulate_spend` |
| Other | `refresh_data` (rebuild the user's data, rate-limited), `save_fact` (remember a fact the user told Jeff) |

The system prompt, tool specs, streaming loop and output filter are in
`server/src/backend/adapters/jeff.py`.

## Data access and safety

What this local build enforces:

- **Fixed queries.** Every tool is a pre-written, parameterized query, so
  model output never becomes SQL.
- **Explicit allow-lists.** `JEFF_READABLE_TABLES` lists the tables the tools
  may read. `FORBIDDEN_COLUMNS` lists the columns they must never select,
  such as account numbers and bank transaction IDs, so identifiers cannot
  reach the prompt.
- **Hard limits:** at most 20 rows per result and 8 tool rounds per turn.
- **Errors come back as data.** A bad argument or a failed query returns
  `{"error": ...}`, and Jeff says what he couldn't fetch instead of guessing.
- **Output filter.** Anything shaped like an account number is removed from
  the reply before it reaches the screen.
- **Prompt grounding.** Jeff may not state a dollar amount he cannot point
  to in the State Block or a tool result.

What the code is built for but this local build leaves out:

- **A read-only database role.** `scoped_session` switches into one with
  `SET LOCAL ROLE`.
- **Row-level security per user.** Every session sets
  `app.current_user_id` for the policies to use.

The demo database has a single user and no per-service roles, so
`Settings.db_role` is `None` and no RLS policies are created. In a multi-user
deployment these two layers are what keep one user's tools from seeing
another user's rows.

## The demo user

Sam lives in Sydney, has a mortgage with an offset account and is paid
fortnightly. The data covers six months up to today:

| | per month (about) |
|---|---|
| Income | $7,840 (2 pays of $3,920; some months get 3), quarterly ETF distributions |
| Committed | $3,300–3,850: home loan $2,650, utilities, Bupa, NRMA, quarterly council rates and water |
| Wealth | $1,100–1,400: $300 offset sweep each payday, $500 ETF on the 15th |
| Consumption | $2,400–3,700: groceries, eating out, fuel, shopping, subscriptions… |

Two events are planted so there is something to talk about:

- a $189.90 concert on the 1st tips Entertainment over its $150 budget;
- Spotify rose from $13.99 to $15.99 two months ago.

There is also a Japan trip savings goal ($3,450 of $6,000), and upcoming
bills appear as insight cards.

Questions worth asking (the first four each get a figure):

- *Why am I over budget on entertainment?*
- *When do I actually get to Japan?*
- *What's coming out before payday?*
- *Did Spotify go up?*
- *Where did my money go last month, and how does it compare to the month before?*
- *Could I put an extra $400 a month into the offset for the next year?*
- *Can I afford a $350 dinner this weekend?*

## Project layout

| Path | What it is |
|---|---|
| `server/src/backend/adapters/jeff.py` | System prompt, tool specs, Bedrock client, streaming loop, output filter |
| `server/src/backend/adapters/demo_jeff.py` | Scripted client for `make api-demo` |
| `server/src/backend/repository/jeff_tools.py` | The twelve tools and their safety checks |
| `server/src/backend/routes/` | HTTP routes: streaming turn, conversations, insights, header summary |
| `server/src/backend/demo/` | Synthetic persona, State Block builder, insight generator, seed script |
| `web/lib/screens/jeff_screen.dart` | The chat screen |
| `web/lib/widgets/figure_chat/` | Verdict extraction and the figure renderers |
| `web/lib/widgets/ai/jeff_rich.dart` | Parser for `ub:table`, `ub:chart` and `ub:figure` blocks |
| `web/lib/services/api/api_client.dart` | HTTP client; streams SSE through `fetch()` |

## Implementation notes

- **Streaming on the web.** Dio's web adapter uses XMLHttpRequest with an
  `arraybuffer` response, which only hands over the body when the request
  finishes, so a streamed answer would appear all at once. The client reads
  the `fetch()` body as a `ReadableStream` instead, so each SSE frame shows up
  as it is generated.
- **Inclusive date windows.** The model asks for months as inclusive date
  ranges, and the cashflow queries filter with `transaction_date <= end`.
  Adding a day to the end, as the tools once did, pulled the 1st of the next
  month, which is mortgage day, into "last month". It doubled November's
  repayments. `server/tests/test_tool_windows.py` pins the fix.
- **Known quirk.** When Jeff writes a sentence, calls a tool, then keeps
  writing, the two parts are joined with no break between them ("Let me pull
  the transactions.Ticketek on day one.").

## Tests

```bash
make test   # server tests against a separate jeff_test database, then flutter analyze and flutter test
```

No test calls Bedrock. The server tests run with `JEFF_MODEL_ID=""`, which
swaps in a "sleeping" client. Everything else runs for real: the State Block
read, SSE framing, persistence, cards, CORS, date windows, the scripted
client and the summary endpoint. The web tests cover the `ub:figure` parser
and verdict extraction.

## Troubleshooting

- **"Jeff is sleeping"**: `JEFF_MODEL_ID` is empty. Unset it to get the default model.
- **"Oof, my brain glitched"** with `AccessDeniedException` or
  `UnrecognizedClientException` in the API log: the AWS identity cannot invoke
  the model. Check `aws sts get-caller-identity --profile <p>`, and check
  that the account lists `au.anthropic.claude-sonnet-4-6` in
  `aws bedrock list-inference-profiles --region ap-southeast-2`.
- **Old screen after an update**: clear the site data in the browser
  (DevTools → Application → Clear site data), or use a private window.
- **Port in use**: the DB is on 5436, the API on 8000 (`PORT=`), the web app
  on 5173 (`make web WEB_PORT=…`). If the API moves, start the web app with
  `--dart-define=API_BASE_URL=http://localhost:<port>`.
- **CORS error in the browser console**: the API only allows `localhost` and
  `127.0.0.1` origins, on any port.
