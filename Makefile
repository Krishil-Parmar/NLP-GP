# Jeff standalone demo. Run from this folder.
#
#   make db      start Postgres (Docker, port 5436)
#   make seed    (re)build the demo database: schema + synthetic persona
#   make api     Jeff's API on http://127.0.0.1:8000 (uses AWS creds for Bedrock)
#   make api-demo  same API with scripted replies: no Bedrock, no AWS
#   make web     the chat UI in Chrome, hot reload (http://localhost:5173)
#
# Other: make web-release (faster-loading release build), make test, make down

WEB_PORT ?= 5173

.PHONY: db seed api api-demo web web-release test down

db:
	docker compose up -d --wait

seed:
	cd server && uv run python -m backend.demo.seed

api:
	cd server && uv run python -m backend

api-demo:
	cd server && JEFF_MODEL_ID=demo uv run python -m backend

web:
	cd web && flutter run -d chrome --web-port $(WEB_PORT)

web-release:
	cd web && flutter build web --release
	@echo "Serving web/build/web on http://localhost:$(WEB_PORT)"
	cd web/build/web && python3 -m http.server $(WEB_PORT) --bind 127.0.0.1

test:
	cd server && uv run pytest -q
	cd web && flutter analyze && flutter test

down:
	docker compose down
