# morning-brief



Personalised Markdown morning briefings for specific profiles

## Project tracking

The plan and progress are tracked in Linear:

**[Morning Briefing project in Linear](https://linear.app/micla-taskflow/project/morning-briefing-7c7b707e0eee)**

Issues live there; code and pull requests stay on GitHub.

## Repository guide

| File | What it holds |
| --- | --- |
| [task.md](task.md) | The brief from the assessors |
| [decisions/requirements.md](decisions/requirements.md) | The requirements in build order, including optional extensions and stretch goals |
| [Assumptions](decisions/requirements.md#assumptions) | What I assumed where the brief is silent |
| [Open questions](decisions/requirements.md#open-questions-sent-to-the-team) | Questions sent to the team, and what I'm assuming until they answer |
| [decisions/step-by-step-approach.md](decisions/step-by-step-approach.md) | How I worked through the project, step by step, and the reasoning behind each decision |
| [decisions/](decisions/) | Options considered and open decisions: process layout, RAG pipeline, Index and Generate requirements |
| [docs/architecture.md](docs/architecture.md) | One-page architecture: diagrams, what's decided, what's open |
| [docs/backend.md](docs/backend.md) | Backend layout, conventions, testing, and the status of each core backend decision |
| [docs/pipeline.md](docs/pipeline.md) | Pipeline layout, rules, how to run `brief` and how it is tested |
| [docs/ingestion.md](docs/ingestion.md) | The steps of ingestion (the Index pipeline), at a high level, and what is built |
| [docs/retrieval.md](docs/retrieval.md) | The steps of retrieval (the first half of Generate), at a high level, and what is still open |
| [docs/testing.md](docs/testing.md) | How the project is tested, what each test covers, and where to see coverage |
| [docs/data-model.md](docs/data-model.md) | The data model, with decisions; its model reference is generated from the code |
| [docs/adr/](docs/adr/) | Architecture decision records |
| [code-structure.md](code-structure.md) | Engineering preferences: every module tested, every pipeline component swappable |
| `sample-data/sources_06-05-25.json` | A sample of 273 scraped web sources: the source format, used for tests and the demo. Not committed: put the file from the task here |
| [docs/agents/](docs/agents/) | How coding agents work with this repo (issue tracker, triage labels, domain docs) |

## Running the program

The walking skeleton runs: a FastAPI backend serves Markdown briefings, and a React frontend displays them. The briefings are placeholders for now (Requirement 1). The pipeline will replace them.

Prerequisites: [uv](https://docs.astral.sh/uv/) (it installs Python 3.14 for you) and Node.js 20 or later.

```bash
# Backend: http://localhost:8000, interactive docs at /docs
cd backend
uv sync
uv run fastapi dev

# Frontend: http://localhost:5173 (in a second terminal)
cd frontend
npm install
npm run dev
```

Open http://localhost:5173 and pick a user. The Vite dev server forwards `/api` to the backend. To use another backend port, set `VITE_API_URL=http://localhost:8011` before `npm run dev`.

### Tests

```bash
cd backend && uv run pytest && uv run ruff check . && uv run mypy app tests scripts
cd pipeline && uv run pytest && uv run ruff check . && uv run mypy pipeline brief tests
cd frontend && npm test && npm run build
```

### Layout

The layout follows [full-stack-fastapi-template](https://github.com/fastapi/full-stack-fastapi-template), cut down to what the docs call for so far: no deployment files, Docker, Traefik, CI, JWT auth, email, Postgres, Alembic or Playwright.

| Path | What it holds |
| --- | --- |
| `backend/app/api/routes/` | `GET /api/v1/health`, `GET /api/v1/login/users` (stub login), `GET /api/v1/me`, `GET /api/v1/me/briefings`, `GET /api/v1/me/briefings/latest`, `GET /api/v1/me/briefings/{id}` |
| `backend/app/api/deps.py` | `get_current_user`, the one place access control lives. For now it trusts an `X-User-Id` header (stub login), and real auth replaces it later |
| `backend/app/models.py` | The data model. [docs/data-model.md](docs/data-model.md) is generated from it: run `uv run python -m scripts.gen_data_model_doc` after changing a model |
| `backend/app/store.py` | `UserStore` and `BriefingStore` interfaces, with file-backed and in-memory implementations. The App DB slots in here later |
| `backend/data/` | `users.json` (the two profiles from the brief) and `briefings/<user_id>/<YYYY-MM-DD>.md` |
| `backend/tests/` | Route, store-contract, OpenAPI and doc-freshness tests. `pytest` fails below 95% coverage |
| `pipeline/` | A separate project: the Index pipeline and the `brief` command. It shares no code with `backend/` and meets it only in the App DB ([docs/pipeline.md](docs/pipeline.md)) |
| `frontend/src/` | `api.ts` (typed client), `App.tsx`, `components.tsx` (login, profile, briefing list, Markdown view) |

The OpenAI API key goes in a `.env` file in the repo root. It is git-ignored, so it won't be committed.
