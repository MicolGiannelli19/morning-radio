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
| [docs/rag/rag.md](docs/rag/rag.md) | RAG pipeline layout, rules, how to run `brief` and how it is tested |
| [docs/rag/ingestion.md](docs/rag/ingestion.md) | The steps of ingestion (the Index pipeline), at a high level |
| [rag/notebooks/index/](rag/notebooks/index/overview.ipynb) | The Index pipeline in pictures: an overview, and one notebook per step |
| [docs/rag/retrieval.md](docs/rag/retrieval.md) | The steps of retrieval (the first half of Generate), at a high level, and what is still open |
| [docs/ci-and-testing/testing.md](docs/ci-and-testing/testing.md) | How the project is tested, what each test covers, and where to see coverage |
| [docs/data-model.md](docs/data-model.md) | The data model, with decisions; its model reference is generated from the code |
| [docs/adr/](docs/adr/) | Architecture decision records |
| [.claude/skills/design-review/](.claude/skills/design-review/SKILL.md) | The design rules every change is checked against, by `/design-review` and in CI |
| [docs/ci-and-testing/design-review.md](docs/ci-and-testing/design-review.md) | How the design review works, and how to swap each part |
| `sample-data/sources_06-05-25.json` | A sample of 273 scraped web sources: the source format, used for tests and the demo. Not committed: put the file from the task here |
| [docs/agents/](docs/agents/) | How coding agents work with this repo (issue tracker, triage labels, domain docs) |

## Running the program

The walking skeleton runs: a FastAPI backend serves Markdown briefings, and a React frontend displays them. `make dev` shows placeholder briefings (Requirement 1). `make demo` replaces them with briefings the RAG pipeline writes from the sample.

### Prerequisites

| Tool | Version | Why |
| --- | --- | --- |
| [uv](https://docs.astral.sh/uv/getting-started/installation/) | any recent | Installs Python 3.14 and the backend and RAG pipeline dependencies |
| [Node.js](https://nodejs.org/) | 20.19+ or 22.12+ (Vite's minimum) | Runs the frontend |
| [Docker](https://docs.docker.com/get-started/get-docker/) with Compose | any recent | Runs Postgres and Qdrant for the tests and for an index that is kept. Not needed for `make dev` |
| `make`, `curl` | system | Preinstalled on macOS and most Linux distributions |

Check with `uv --version` and `node --version`.

### Quick start

```bash
make install   # backend and rag (uv sync) and frontend (npm ci) dependencies
make dev       # backend and frontend together; Ctrl-C stops both
```

Then open http://localhost:5173 and pick a user (stub login: Person 1 or Person 2). You'll see their profile, their newest briefing, and the list of past briefings. The API's interactive docs are at http://127.0.0.1:8000/docs.

`make dev` runs [scripts/dev.sh](scripts/dev.sh). The script:

- installs backend and frontend dependencies on first run if `make install` was skipped,
- refuses to start if a port is already in use, and says how to pick another,
- waits for the backend's health check, then prints the URLs,
- prefixes each log line with `[backend]` or `[frontend]`, and stops both servers when either one exits or you press Ctrl-C.

If ports 8000 or 5173 are taken, choose others:

```bash
make dev BACKEND_PORT=8011 FRONTEND_PORT=5183
```

### Demo with real briefings

```bash
make demo      # needs Docker, sample-data/ and OPENAI_API_KEY in .env. It makes paid OpenAI calls
```

It indexes the sample as of 6 May 2025, writes both users' briefings, and runs the app on them. Enriching and embedding the sample is paid for once, because later runs skip what is unchanged, and each run writes both briefings again. Without a key it runs on offline stand-ins, whose choice of sources means nothing.

The demo is kept apart from everything else: its profiles, briefings and run records are in `demo-data/` (git-ignored), and its index is in its own Compose project, `morning-brief-demo`. After editing a profile in the app, run `make demo-generate` in another terminal. `make demo-clean` deletes the demo, which is also needed after running it without a key, or to enrich sources that were indexed before the enricher was real.

### All commands

Run `make help` to list them.

| Command | What it does |
| --- | --- |
| `make install` | Install backend, RAG pipeline and frontend dependencies |
| `make dev` | Run backend and frontend together |
| `make demo` | Index the sample, write both briefings and run the app on them. Makes paid OpenAI calls |
| `make demo-generate`, `make demo-clean` | Write the demo's briefings again (paid), and delete the demo |
| `make backend` | Run only the backend, reloading on code changes |
| `make frontend` | Run only the frontend. It forwards `/api` to `BACKEND_PORT` |
| `make stores`, `make stores-down` | Start and stop the index's Postgres and Qdrant. `INDEX_DB_PORT` and `QDRANT_PORT` change their ports |
| `make migrate` | Create or update the index's tables and vector collection |
| `make test` | Backend and RAG pipeline tests (pytest, with the coverage floor) and frontend tests (Vitest). Starts the stores first |
| `make lint` | Ruff and mypy in both Python projects, and the TypeScript type-check |
| `make check` | `lint`, then `test`. CI runs this |
| `make build` | Production build of the frontend into `frontend/dist` |
| `make clean` | Remove `.venv`, `node_modules`, build output and caches |

To run the two servers in separate terminals instead, use `make backend` in one and `make frontend` in the other, passing the same `BACKEND_PORT` to both.

Without `make`, these are the underlying commands:

```bash
cd backend && uv sync && uv run fastapi dev --host 127.0.0.1 --port 8000
cd frontend && npm ci && VITE_API_URL=http://127.0.0.1:8000 npm run dev -- --port 5173
```

### Configuration

| Setting | Where | Default | What it does |
| --- | --- | --- | --- |
| `BACKEND_PORT`, `FRONTEND_PORT` | `make` variables or environment | `8000`, `5173` | Ports for `make dev`, `make backend` and `make frontend` |
| `VITE_API_URL` | environment, frontend | `http://127.0.0.1:8000` | Where the Vite dev server forwards `/api` |
| `DATA_DIR` | `.env` or environment, backend | `backend/data` | Folder holding `users.json` and `briefings/` |
| `APP_DATA_DIR` | `.env` or environment, RAG pipeline | `backend/data` | The same folder, as `brief` sees it. It reads profiles from it, and saves briefings and run records in it |
| `INDEX_DATABASE_URL`, `QDRANT_URL` | `.env` or environment, RAG pipeline | none | The index's Postgres and Qdrant. Set both, or neither for in-memory stores that forget everything after a run |
| `QDRANT_API_KEY`, `QDRANT_COLLECTION` | `.env` or environment, RAG pipeline | none, `index` | For a Qdrant that needs a key, and the collection to use in it |
| `OPENAI_API_KEY` | `.env` or environment, RAG pipeline | none | With the index's stores set, `brief index` enriches and embeds with it and `brief generate` writes with it. Both are paid for. Without it, offline stand-ins |

Copy [.env.example](.env.example) to `.env` in the repo root. Put one `KEY=value` per line: a bare key with no name can't be read, and the backend logs `python-dotenv could not parse statement`. `.env` is git-ignored, so it won't be committed.

### Calling the API directly

Every `/me` route needs the stub-login header `X-User-Id`. Without it, or with an unknown user, the API answers `401`.

```bash
curl http://127.0.0.1:8000/api/v1/health
curl http://127.0.0.1:8000/api/v1/login/users
curl -H "X-User-Id: policy-analyst" http://127.0.0.1:8000/api/v1/me
curl -H "X-User-Id: policy-analyst" http://127.0.0.1:8000/api/v1/me/briefings
curl -H "X-User-Id: startup-founder" http://127.0.0.1:8000/api/v1/me/briefings/latest
curl -H "X-User-Id: startup-founder" http://127.0.0.1:8000/api/v1/me/briefings/2025-05-05
```

### Adding or changing briefings

Briefings are plain files, whether `brief generate` writes them or you do. Users and profiles are in `backend/data/users.json`. To add a briefing, create `backend/data/briefings/<user_id>/<YYYY-MM-DD>.md`: the file name is the id and date, and the first `# ` heading is the headline. The backend reads the files on every request, so new briefings appear without a restart.

### Troubleshooting

| Symptom | Fix |
| --- | --- |
| `error: port 8000 is already in use` | Another app holds the port. Run `make dev BACKEND_PORT=8011 FRONTEND_PORT=5183` |
| The page loads but shows "Could not load users." | The backend isn't running, or the frontend forwards to the wrong port. Use `make dev`, or pass the same `BACKEND_PORT` to `make backend` and `make frontend` |
| `401 Unknown or missing user` | Send `X-User-Id` with an id from `GET /api/v1/login/users` |
| `python-dotenv could not parse statement` | A line in `.env` isn't `KEY=value`. See [.env.example](.env.example) |
| `Postgres isn't running` or `Qdrant isn't running` in the tests | Run `make stores` |
| `make stores` says a port is already allocated | Run `make stores INDEX_DB_PORT=5434 QDRANT_PORT=6335`, and pass the same to `make test` |
| `the stores aren't set up` | Run `make migrate` |
| Vite says the Node.js version is unsupported | Upgrade Node.js to 20.19+ or 22.12+ |

### Tests

```bash
make test    # or: make check, to lint and type-check as well
```

To run one project's checks on its own, and for what each test covers, see [docs/ci-and-testing/testing.md](docs/ci-and-testing/testing.md).

CI runs `make check` on every push to `main` and on every pull request ([.github/workflows/ci.yml](.github/workflows/ci.yml)).

### Design review

Every pull request is checked by the `design-review` Claude skill, which holds the design rules ([.claude/skills/design-review/](.claude/skills/design-review/SKILL.md)). Breaking a **rule** (R1–R8) fails the check. **Preferences** only get a comment. The findings appear as one PR comment, which updates in place, and as notes on the lines of the diff.

Run the same check locally before opening a PR, from Claude Code in the repo:

```
/design-review            # compares HEAD against origin/main
/design-review <base>     # or against any branch or commit
```

The CI job ([.github/workflows/design-review.yml](.github/workflows/design-review.yml)) runs on a Claude subscription rather than the API, so it costs nothing extra but counts against the subscription's usage limits. To set it up, create a token with `claude setup-token` and store it as the repository secret `CLAUDE_CODE_OAUTH_TOKEN` (`gh secret set CLAUDE_CODE_OAUTH_TOKEN`). If the limit runs out, the check fails; re-run it once the limit resets.

To change what is checked, edit the skill. CI runs the base branch's copy, so a rule change applies to pull requests only once it is merged. To swap the model, the payment method or the reviewer itself, see [docs/ci-and-testing/design-review.md](docs/ci-and-testing/design-review.md).

### Layout

The layout follows [full-stack-fastapi-template](https://github.com/fastapi/full-stack-fastapi-template), cut down to what the docs call for so far: no deployment files, Traefik, JWT auth, email, Alembic or Playwright, and no database for the app yet.

| Path | What it holds |
| --- | --- |
| `backend/app/api/routes/` | `GET /api/v1/health`, `GET /api/v1/login/users` (stub login), `GET /api/v1/me`, `GET /api/v1/me/briefings`, `GET /api/v1/me/briefings/latest`, `GET /api/v1/me/briefings/{id}` |
| `backend/app/api/deps.py` | `get_current_user`, the one place access control lives. For now it trusts an `X-User-Id` header (stub login), and real auth replaces it later |
| `backend/app/models.py` | The data model. [docs/data-model.md](docs/data-model.md) is generated from it: run `uv run python -m scripts.gen_data_model_doc` after changing a model |
| `backend/app/store.py` | `UserStore` and `BriefingStore` interfaces, with file-backed and in-memory implementations. The App DB slots in here later |
| `backend/data/` | `users.json` (the two profiles from the brief) and `briefings/<user_id>/<YYYY-MM-DD>.md` |
| `backend/tests/` | Route, store-contract, OpenAPI and doc-freshness tests. `pytest` fails below 95% coverage |
| `rag/` | A separate project, the RAG pipeline: the Index and Generate pipelines and the `brief` command. It shares no code with `backend/` and meets it only in the App DB ([docs/rag/rag.md](docs/rag/rag.md)) |
| `frontend/src/` | `api.ts` (typed client), `App.tsx`, `components.tsx` (login, profile, briefing list, Markdown view) |
| `fixtures/app-db/` | An example of the App DB's files, which `rag/` tests that it writes and `backend/` that it reads |
| `compose.yml` | The index's Postgres and Qdrant, for local use |
| `Makefile`, `scripts/dev.sh` | The local commands above. `dev.sh` starts and stops both servers together |
| `.env.example` | The settings the root `.env` can hold |
| `.github/workflows/ci.yml` | CI: `make check` (lint, type-check, tests) on every push and pull request |
| `.github/workflows/design-review.yml`, `.claude/skills/design-review/` | The design review: the CI job and the skill it runs |
