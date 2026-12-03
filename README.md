# Jeff, standalone

Jeff is Velm's AI money assistant. This folder runs him on his own, locally: the
real backend (system prompt, tool belt, streaming, saved conversations, insight
cards) and the real Flutter chat screen built for the web. Nothing is hosted.
It serves one synthetic user, so there is no login.

```
 Flutter web (localhost:5173)        Litestar API (127.0.0.1:8000)            Amazon Bedrock
 ┌──────────────────────────┐  SSE  ┌─────────────────────────────────┐ Converse ┌───────────────────┐
 │ AIScreen, sidebar,       │ ────▶ │ /api/v1/ai/stream  (Jeff turn)  │ ───────▶ │ au.anthropic.     │
 │ markdown/chart/table,    │       │ /api/v1/ai/conversations (CRUD) │ ◀─────── │ claude-sonnet-4-6 │
 │ insight cards            │ ◀──── │ /api/v1/jeff/insights           │  tools   └───────────────────┘
 └──────────────────────────┘       └───────────────┬─────────────────┘
                                                    │ SQLAlchemy (asyncpg)
                                          Postgres 16 in Docker (5436)
                                          app / analytics / sts / goals
```

## Run it

Prerequisites: Docker, [uv](https://docs.astral.sh/uv/), Flutter 3.41+, and AWS
credentials that can invoke `au.anthropic.claude-sonnet-4-6` in `ap-southeast-2`.

```bash
make db                       # Postgres in Docker
make seed                     # schema + six months of synthetic data; prints the State Block
AWS_PROFILE=<your-profile> make api   # terminal 1: the API
make web                      # terminal 2: opens the chat in Chrome
```

Or put `AWS_PROFILE=<your-profile>` in `server/.env` (copy `server/.env.example`) and run
`make api` on its own.

`make web-release` builds and serves a release bundle instead of the debug
session. It loads much faster (one compiled bundle instead of ~700 debug
scripts), which is better for a live demo.

**Re-run `make seed` on the morning of a demo.** The data is generated relative
to today, so a fresh seed puts "this month", payday and the upcoming bills in
the right place. Seeding also deletes saved chats.

No AWS credentials? Set `JEFF_MODEL_ID=` (empty). Jeff then answers "sleeping",
and everything else (UI, conversations, cards) still works.

## The demo persona

Sam lives in Sydney, has a mortgage with an offset account and is paid
fortnightly. The data covers six months to today:

| | per month (about) |
|---|---|
| Income | $7,840 (2 pays of $3,920; some months get 3), quarterly ETF distributions |
| Committed | $3,300–3,850: Westpac home loan $2,650, utilities, Bupa, NRMA, quarterly council rates and water |
| Wealth | $1,100–1,400: $300 offset sweep each payday, $500 ETF on the 15th |
| Consumption | $2,400–3,700: groceries, eating out, fuel, shopping, subscriptions… |

Two things are planted so there is something to talk about: a $189.90 concert
on the 1st tips Entertainment over its $150 budget, and Spotify rose from $13.99
to $15.99 two months ago. Upcoming bills show up as cards as well.

Questions worth asking:

- *Why am I over budget on entertainment?* (or tap the card)
- *Where did my money go last month, and how does it compare to the month before?*
- *What am I locked into every month?*
- *Could I put an extra $400 a month into the offset for the next year?*
- *Can I afford a $350 dinner this weekend?*
- *How am I tracking on my Japan trip?*

## What came from Velm, and what changed

Copied files are byte-for-byte copies of Velm-Main unless listed under "adapted",
so `diff` against the source is meaningful.

**Server (`server/src`)**

| | |
|---|---|
| Verbatim | `backend/adapters/jeff.py` (prompt, tool specs, streaming loop, feature ladder, polisher), `repository/{cashflow,conversations,jeff_insights,user_state}.py`, `routes/{ai_stream,conversations,jeff_insights}.py`, `api_contracts/*`, `db_schema/base.py` + `models/{app,analytics,goals,sts}.py` |
| Verbatim functions in adapted files | `demo/state_build.py`: `assemble_state_block` (sts-engine); `demo/insights.py`: `generate_candidates` (sts-engine) |
| Adapted | `repository/scoped_session.py` (role optional: no per-service DB roles locally); `routes/ai.py` (refresh hook rebuilds demo data instead of Consent Manager + SQS); `repository/jeff_tools.py` (**bug fix**, below) |
| New | `app.py`, `config.py`, `deps.py`, `middleware/demo_scope.py` (fixed user + request transaction, standing in for JWT auth + `TransactionMiddleware`), `demo/{persona,pipeline,seed}.py` |
| Dropped | Supabase JWT auth, Consent Manager, SQS, audit logger, CloudFront/OAC, the `jeff_ro` role and RLS policies, Alembic migrations, market data |

**Web (`web/lib`)**

| | |
|---|---|
| Verbatim | `screens/ai_screen.dart`, all of `widgets/ai/`, models, providers, repositories, theme, `adaptive_dialog`, `tap_scale`, `haptics`, `money_format`, the Rive loading animation |
| New | `services/api/api_client.dart`: same interface, no auth, and **SSE over `fetch()`** (below); `main.dart`: the app plus an insight-card band (Velm shows the cards on Home) |

### Two things found while extracting

1. **Month windows counted the 1st of the next month (bug in Velm, fixed here).**
   `jeff_tools._require_window` adds a day to the model's inclusive end date,
   on the belief that `cashflow.py` queries are half-open. They are not:
   `_window_filters` uses `transaction_date <= end`. So "how did November go"
   included 1 December, which is mortgage day. November came back with two
   repayments ($10,526.64 of debits instead of $7,568.14). `get_cashflow`,
   `compare_periods` and anything built on them are affected in Velm today.
   The fix is one line; `server/tests/test_tool_windows.py` pins it.
2. **Velm's web build does not stream Jeff.** Dio's web adapter is
   XMLHttpRequest with `responseType = 'arraybuffer'`, so the body (every SSE
   frame) only arrives when the request finishes, so on web the whole answer
   appears at once. (Native builds use Dio's IO adapter instead.) The demo client reads the `fetch()` body as a
   `ReadableStream`, and frames arrive as they are generated.

Also inherited and left alone: when Jeff writes a sentence, calls a tool, then
keeps writing, the two rounds are joined with no break between them ("Let me
pull the transactions.Ticketek on day one."). That is what Velm does too.

## Tests

```bash
make test     # server: 7 tests against a separate jeff_test database; web: flutter analyze
```

The server tests never call Bedrock: `JEFF_MODEL_ID=""` swaps in the
"sleeping" client, and everything else (State Block read, SSE framing,
persistence, cards, CORS) runs for real.

## Troubleshooting

- **"Jeff is sleeping"**: `JEFF_MODEL_ID` is empty. Unset it to get the default.
- **"Oof, my brain glitched"** with `AccessDeniedException` or
  `UnrecognizedClientException` in the API log: the AWS identity cannot invoke
  the model. Check `aws sts get-caller-identity --profile <p>` and that the
  account lists `au.anthropic.claude-sonnet-4-6` in
  `aws bedrock list-inference-profiles --region ap-southeast-2`.
- **Port in use**: the DB is on 5436 (chosen to avoid other local Postgres containers), the API
  on 8000 (`PORT=`), the web app on 5173 (`make web WEB_PORT=…`). If the API
  moves, start the web app with `--dart-define=API_BASE_URL=http://localhost:<port>`.
- **CORS error in the browser console**: the API only allows `localhost` and
  `127.0.0.1` origins, on any port.
