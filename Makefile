# Local development commands. Run `make help` to list them.
# Ports can be overridden: make dev BACKEND_PORT=8011 FRONTEND_PORT=5183
#                          make test INDEX_DB_PORT=5434 QDRANT_PORT=6335

BACKEND_PORT ?= 8000
FRONTEND_PORT ?= 5173

.DEFAULT_GOAL := help
.PHONY: help install dev backend frontend stores stores-down migrate test lint check build clean

help: ## List the available commands
	@grep -E '^[a-z-]+:.*## ' $(MAKEFILE_LIST) | awk 'BEGIN {FS = ":.*## "} {printf "  make %-12s %s\n", $$1, $$2}'

install: ## Install backend and rag (uv) and frontend (npm) dependencies
	cd backend && uv sync
	cd rag && uv sync
	cd frontend && npm ci

dev: ## Run backend and frontend together (Ctrl-C stops both)
	BACKEND_PORT=$(BACKEND_PORT) FRONTEND_PORT=$(FRONTEND_PORT) ./scripts/dev.sh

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
