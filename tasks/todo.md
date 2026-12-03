# Jeff standalone (jeff-nlp) — extraction plan

Goal: run Velm's Jeff AI assistant (backend + Flutter web frontend) locally as a
standalone demo. No hosting, no auth, one synthetic demo user.

Decisions (2026-12-03, with the user):
- LLM: AWS Bedrock via local AWS profile, `au.anthropic.claude-sonnet-4-6` (adapter kept verbatim).
- Data: deterministic synthetic AU persona, seeded into a local Postgres 16 (Docker).
- Frontend: the real Flutter Jeff screen, built for web (`flutter run -d chrome`).

## Backend (`server/`)
- [x] Vendor packages with original names so copied files stay diff-able against Velm-Main:
      `api_contracts` (subset), `db_schema` (base + app/analytics/goals/sts models), `backend` (Jeff only)
- [x] Verbatim: adapters/jeff.py, repository/{jeff_tools,cashflow,conversations,jeff_insights,user_state}.py,
      routes/{conversations,jeff_insights}.py
- [x] Adapted: scoped_session (role optional, no RLS roles locally), routes/ai.py + ai_stream.py
      (refresh hook → rebuild demo state instead of Consent Manager + SQS)
- [x] New: config.py, deps.py, middleware (demo user + per-request transaction), app.py, __main__ (uvicorn)
- [x] Dropped: Supabase JWT auth, consent manager, SQS, audit logger, OAC/CloudFront, RLS roles, market data

## Database + seed
- [x] docker-compose: postgres:16 on host port 5436 (clear of other local Postgres containers)
- [x] seed: create schemas + tables from vendored models, generate ~6 months of AU transactions,
      derive monthly_spending / bills / income / subs / budgets / sts_outputs / goals / insights,
      build the State Block with the real `assemble_state_block`

## Frontend (`web/`)
- [x] New Flutter project (web only); copy the Jeff import closure (screen, widgets/ai, models, providers,
      repositories, theme, helpers, rive asset)
- [x] Replace ApiClient with a no-auth client (getJson/postJson/request/postSse) against localhost
- [x] main.dart: ProviderScope + theme + AIScreen

## Verify
- [x] Server boots; /health ok; conversations CRUD; stream a real Bedrock turn via curl (tool calls fire)
- [x] `flutter analyze` clean; web build runs; chat end-to-end in Chrome
- [x] README with prerequisites + 4 commands

## Review (2026-12-03)

Done and verified:
- Server: 7 tests pass (`make test`), against a separate `jeff_test` DB, Bedrock off.
- Real Bedrock turns via `make api` (profile from `server/.env`): plain answer, a 4-tool turn
  (get_recurring, project_cashflow, simulate_plan, get_transactions), a saved conversation
  continued from server-held history, prompt cache hitting (12.5k tokens read).
- Web: `flutter analyze` clean; release build drives end to end in headless Chrome:
  cards render, tapping one hands its prompt to the chat, answer streams in, chat saved.
  Browser fetch path measured: 193 SSE chunks spread over 24s (progressive, not buffered).
- 34 copied Dart files byte-identical to Velm-Main; copied Python files verbatim except
  the four listed as adapted in the README.

Found in Velm while extracting (fixed here only, Velm-Main untouched):
1. `jeff_tools._require_window` adds a day to an inclusive end; `cashflow.py` is inclusive.
   Every month window includes the 1st of the next month (November showed 2 mortgages).
2. Velm's web build cannot stream Jeff: Dio's web adapter buffers XHR bodies until done.

Inherited, left as-is: round boundaries are concatenated with no separator
("…the transactions.Ticketek on day one").
