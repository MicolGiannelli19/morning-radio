# Local development commands. Run `make help` to list them.
# Ports can be overridden: make dev BACKEND_PORT=8011 FRONTEND_PORT=5183
#                          make test INDEX_DB_PORT=5434 QDRANT_PORT=6335

BACKEND_PORT ?= 8000
FRONTEND_PORT ?= 5173

.DEFAULT_GOAL := help
# Day 1 is the task's sample less the sources held back for day 2. Day 3 is 51 business, tech, health, football and research pages from 7 May
DEMO_SOURCES ?= $(CURDIR)/sample-data/day1_06-05-25.json
DEMO_STORES := INDEX_DB_PORT=5443 QDRANT_PORT=6343 docker compose --project-name morning-brief-demo
DEMO_ENV := INDEX_DATABASE_URL=postgresql://index@127.0.0.1:5443/index QDRANT_URL=http://127.0.0.1:6343 \
	QDRANT_COLLECTION=demo DATA_DIR=$(CURDIR)/demo-data APP_DATA_DIR=$(CURDIR)/demo-data

.PHONY: help install dev demo demo-generate demo-brief demo-index demo-clean backend frontend stores stores-down migrate test lint check build clean

help: ## List the available commands
	@grep -E '^[a-z0-9-]+:.*## ' $(MAKEFILE_LIST) | awk 'BEGIN {FS = ":.*## "} {printf "  make %-13s %s\n", $$1, $$2}'

install: ## Install backend and rag (uv) and frontend (npm) dependencies
	cd backend && uv sync
	cd rag && uv sync
	cd frontend && npm ci

dev: ## Run backend and frontend together (Ctrl-C stops both)
	BACKEND_PORT=$(BACKEND_PORT) FRONTEND_PORT=$(FRONTEND_PORT) ./scripts/dev.sh

demo: ## Index day 1, write both briefings and run the app. Needs OPENAI_API_KEY in .env
	$(DEMO_STORES) up --detach --wait
	mkdir -p demo-data
	[ -f demo-data/users.json ] || cp backend/data/users.json demo-data/
	cd rag && $(DEMO_ENV) uv run brief index migrate
	cd rag && $(DEMO_ENV) uv run brief index --source $(DEMO_SOURCES) --as-of 2025-05-06
	$(MAKE) demo-generate
	$(DEMO_ENV) $(MAKE) dev

demo-generate: ## Write the demo's briefings again, for example after editing a profile
	cd rag && $(DEMO_ENV) uv run brief generate --all --as-of 2025-05-06

demo-brief: ## Print one briefing for a profile you type, saving nothing (paid). See docs/development.md
	@[ -n "$(PROFILE)" ] || { echo 'Usage: make demo-brief PROFILE='"'"'--position "..." --interest "..." --location "..."'"'"' [AS_OF=YYYY-MM-DD]'; exit 2; }
	cd rag && $(DEMO_ENV) uv run brief generate $(PROFILE) --as-of $(or $(AS_OF),2025-05-06)

demo-index: ## Index SOURCE into the demo's stores as of AS_OF, and write that day's briefings (paid)
	@[ -n "$(SOURCE)" ] && [ -n "$(AS_OF)" ] || { echo "Usage: make demo-index SOURCE=path/to/sources.json AS_OF=YYYY-MM-DD"; exit 2; }
	@[ -f "$(abspath $(SOURCE))" ] || { echo "No such file: $(SOURCE)"; exit 2; }
	cd rag && $(DEMO_ENV) uv run brief index --source $(abspath $(SOURCE)) --as-of $(AS_OF)
	cd rag && $(DEMO_ENV) uv run brief generate --all --as-of $(AS_OF)

demo-clean: ## Delete the demo's index and briefings
	$(DEMO_STORES) down --volumes
	rm -rf demo-data

backend: ## Run only the backend, with auto-reload
	cd backend && uv run fastapi dev --host 127.0.0.1 --port $(BACKEND_PORT)

frontend: ## Run only the frontend, proxying /api to the backend
	cd frontend && VITE_API_URL=http://127.0.0.1:$(BACKEND_PORT) npm run dev -- --port $(FRONTEND_PORT) --strictPort

stores: ## Start the index's Postgres and Qdrant (Docker Compose)
	docker compose up --detach --wait

stores-down: ## Stop them. Their data is kept
	docker compose down

migrate: ## Create or update the index's tables and vector collection
	cd rag && uv run brief index migrate

test: stores ## Run backend, rag and frontend tests. Starts the stores the rag tests use
	cd backend && uv run pytest
	cd rag && REQUIRE_STORES=1 uv run pytest
	cd frontend && npm test

lint: ## Lint and type-check backend, rag and frontend
	cd backend && uv run ruff check . && uv run ruff format --check . && uv run mypy app tests scripts
	cd rag && uv run ruff check . && uv run ruff format --check . && uv run mypy rag brief tests
	cd frontend && npx tsc -b

check: lint test ## Everything CI would run: lint, type-check and tests

build: ## Build the frontend for production into frontend/dist
	cd frontend && npm run build

clean: ## Remove installed dependencies and build output
	rm -rf backend/.venv rag/.venv frontend/node_modules frontend/dist frontend/*.tsbuildinfo
	find backend rag -type d \( -name __pycache__ -o -name .pytest_cache -o -name .mypy_cache -o -name .ruff_cache \) -prune -exec rm -rf {} +
