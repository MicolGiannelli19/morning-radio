# Development

Reference for working on the project: commands, settings, tests and where things are. To run it for the first time, see the [README](../README.md).

## Working on the app

`make dev` runs the backend and frontend on placeholder briefings, without Docker, the sources or a key. The API's interactive docs are then at http://127.0.0.1:8000/docs. It runs [scripts/dev.sh](../scripts/dev.sh), which:

- installs backend and frontend dependencies on first run if `make install` was skipped,
- refuses to start if a port is already in use, and says how to pick another,
- waits for the backend's health check, then prints the URLs,
- prefixes each log line with `[backend]` or `[frontend]`, and stops both servers when either one exits or you press Ctrl-C.

If ports 8000 or 5173 are taken, choose others, for `make dev` or `make demo`:

```bash
make demo BACKEND_PORT=8011 FRONTEND_PORT=5183
```

## What the demo keeps

The demo is kept apart from everything else: its profiles, briefings and run records are in `demo-data/` (git-ignored), and its index is in its own Compose project, `morning-brief-demo` (ports 5443 and 6343). Enriching and embedding the sample is paid for once, because later runs skip what is unchanged, and each run writes both briefings again. `make demo-clean` deletes the demo, which is also needed after running it without a key, or to enrich sources that were indexed before the enricher was real.

To reopen the app without writing the briefings again:

```bash
DATA_DIR=$PWD/demo-data make dev
```

## All commands

Run `make help` to list them.

| Command | What it does |
| --- | --- |
| `make install` | Install backend, RAG pipeline and frontend dependencies |
| `make dev` | Run backend and frontend together, on placeholder briefings |
| `make demo` | Index day 1, write both briefings and run the app on them. Makes paid OpenAI calls |
| `make demo-generate`, `make demo-clean` | Write the demo's briefings again (paid), and delete the demo |
| `make demo-brief PROFILE='...' [AS_OF=...]` | Print one briefing for a profile you type, from the demo's index, and save nothing (paid). See [Trying a profile](#trying-a-profile) |
| `make demo-index SOURCE=... AS_OF=...` | Index a sources file into the demo's stores as of a date, and write that day's briefings (paid) |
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

## Configuration

| Setting | Where | Default | What it does |
| --- | --- | --- | --- |
| `BACKEND_PORT`, `FRONTEND_PORT` | `make` variables or environment | `8000`, `5173` | Ports for `make dev`, `make backend` and `make frontend` |
| `VITE_API_URL` | environment, frontend | `http://127.0.0.1:8000` | Where the Vite dev server forwards `/api` |
| `DATA_DIR` | `.env` or environment, backend | `backend/data` | Folder holding `users.json` and `briefings/` |
| `APP_DATA_DIR` | `.env` or environment, RAG pipeline | `backend/data` | The same folder, as `brief` sees it. It reads profiles from it, and saves briefings and run records in it |
| `INDEX_DATABASE_URL`, `QDRANT_URL` | `.env` or environment, RAG pipeline | none | The index's Postgres and Qdrant. Set both, or neither for in-memory stores that forget everything after a run |
| `QDRANT_API_KEY`, `QDRANT_COLLECTION` | `.env` or environment, RAG pipeline | none, `index` | For a Qdrant that needs a key, and the collection to use in it |
| `OPENAI_API_KEY` | `.env` or environment, RAG pipeline | none | With the index's stores set, `brief index` enriches and embeds with it and `brief generate` writes with it. All are paid for. Without it, offline stand-ins |

Copy [.env.example](../.env.example) to `.env` in the repo root. Put one `KEY=value` per line: a bare key with no name can't be read, and the backend logs `python-dotenv could not parse statement`. `.env` is git-ignored, so it won't be committed.

## Adding or changing briefings

Briefings are plain files, whether `brief generate` writes them or you do. Users and profiles are in `backend/data/users.json`. To add a briefing, create `backend/data/briefings/<user_id>/<YYYY-MM-DD>.md`: the file name is the id and date, and the first `# ` heading is the headline. The backend reads the files on every request, so new briefings appear without a restart.

## Trying a profile

To see the briefing a profile would get without adding a user, give the profile as flags. Repeat `--interest` for each interest. The briefing is printed and nothing is saved:

```bash
make demo-brief PROFILE='--position "Tech Startup Founder" --interest "Artificial intelligence" --interest "Venture capital" --location "UK"' AS_OF=2025-05-07
```

This is `brief generate --position ... --interest ... --location ...` against the demo's stores. `AS_OF` defaults to 2025-05-06.

## Troubleshooting

| Symptom | Fix |
| --- | --- |
| `error: port 8000 is already in use` | Another app holds the port. Run `make dev BACKEND_PORT=8011 FRONTEND_PORT=5183` |
| The briefings' sources look random | There was no key when the demo ran. Set `OPENAI_API_KEY` in `.env`, run `make demo-clean`, then `make demo` |
| The page loads but shows "Could not load users." | The backend isn't running, or the frontend forwards to the wrong port. Use `make dev`, or pass the same `BACKEND_PORT` to `make backend` and `make frontend` |
| `401 Unknown or missing user` | Send the stub login header `X-User-Id`, with an id from `GET /api/v1/login/users` |
| `python-dotenv could not parse statement` | A line in `.env` isn't `KEY=value`. See [.env.example](../.env.example) |
| `Postgres isn't running` or `Qdrant isn't running` in the tests | Run `make stores` |
| `make stores` says a port is already allocated | Run `make stores INDEX_DB_PORT=5434 QDRANT_PORT=6335`, and pass the same to `make test` |
| `the stores aren't set up` | Run `make migrate` |
| Vite says the Node.js version is unsupported | Upgrade Node.js to 20.19+ or 22.12+ |

## Logs

`brief` logs its progress to stderr, apart from the results it prints to stdout. Each line starts with the time (`HH:MM:SS`), and the level is shown only for a warning or an error. Libraries only log warnings and errors.

| Command | What is logged |
| --- | --- |
| `brief index` | The run's start, a progress line about every 10% of the sources (so a big run logs the same few lines), a table of the sources in and out and the time taken for each step (load, clean, date, enrich, embed, store), and the run's end. A run that stops says at which source and with which type of error |
| `brief generate` | The run's start and end, each user's start and end, and for retrieve, write and render what went in, what came out and the time taken |

```text
07:24:39 Index progress  218 of 218 sources (100%), 191 indexed, 1.4s so far
07:24:39 Index steps           in  out   time
07:24:39 Index steps  load    218  214  1.11s
07:24:39 Index steps  clean   214  213  1.33s
```

Logs show the first 8 characters of the run id, and the Run record has it in full. `enrich` counts the sources that also passed the checks after it, and `load` is timed over the whole first pass, which also cleans each source to choose one version per URL. Logs hold no profile, prompt or briefing text. They aren't saved: to keep them, add `2> run.log` to the command.

## Tests

```bash
make test    # or: make check, to lint and type-check as well
```

They need Docker, but no key, and cost nothing. To run one project's checks on its own, and for what each test covers, see [testing.md](ci-and-testing/testing.md).

CI runs `make check` on every push to `main` and on every pull request ([ci.yml](../.github/workflows/ci.yml)).

## Design review

Every pull request is checked by the `design-review` Claude skill, which holds the design rules ([SKILL.md](../.claude/skills/design-review/SKILL.md)). Breaking a **rule** (R1–R8) fails the check. **Preferences** only get a comment. The findings appear as one PR comment, which updates in place, and as notes on the lines of the diff.

Run the same check locally before opening a PR, from Claude Code in the repo:

```
/design-review            # compares HEAD against origin/main
/design-review <base>     # or against any branch or commit
```

The CI job ([design-review.yml](../.github/workflows/design-review.yml)) runs on a Claude subscription rather than the API, so it costs nothing extra but counts against the subscription's usage limits. To set it up, create a token with `claude setup-token` and store it as the repository secret `CLAUDE_CODE_OAUTH_TOKEN` (`gh secret set CLAUDE_CODE_OAUTH_TOKEN`). If the limit runs out, the check fails; re-run it once the limit resets.

To change what is checked, edit the skill. CI runs the base branch's copy, so a rule change applies to pull requests only once it is merged. To swap the model, the payment method or the reviewer itself, see [design-review.md](ci-and-testing/design-review.md).

## Documents

| File | What it holds |
| --- | --- |
| [task.md](../task.md) | The brief from the assessors |
| [requirements.md](../decisions/requirements.md) | The requirements in build order, including optional extensions and stretch goals |
| [Assumptions](../decisions/requirements.md#assumptions) | What I assumed where the brief is silent |
| [Open questions](../decisions/requirements.md#open-questions-sent-to-the-team) | Questions sent to the team, and what I'm assuming until they answer |
| [requirements-status.md](../decisions/requirements-status.md) | Each requirement, and whether it was met |
| [known-gaps.md](../decisions/known-gaps.md) | What is known to be missing or wrong, and what comes next |
| [step-by-step-approach.md](../decisions/step-by-step-approach.md) | How I worked through the project, step by step, and the reasoning behind each decision |
| [decisions/](../decisions/) | Options considered and open decisions: process layout, RAG pipeline, Index and Generate requirements |
| [architecture.md](architecture.md) | One-page architecture: diagrams, what's decided, what's open |
| [backend.md](backend.md) | Backend layout, conventions, testing, and the status of each core backend decision |
| [rag.md](rag/rag.md) | RAG pipeline layout, rules, how to run `brief` and how it is tested |
| [ingestion.md](rag/ingestion.md) | The steps of ingestion (the Index pipeline), at a high level |
| [notebooks](../rag/notebooks/index/overview.ipynb) | The Index pipeline in pictures: an overview, and one notebook per step. Documentation only |
| [retrieval.md](rag/retrieval.md) | The steps of retrieval (the first half of Generate), at a high level, and what is still open |
| [testing.md](ci-and-testing/testing.md) | How the project is tested, what each test covers, and where to see coverage |
| [data-model.md](data-model.md) | The data model, with decisions; its model reference is generated from the code |
| [adr/](adr/) | Architecture decision records |
| [design-review skill](../.claude/skills/design-review/SKILL.md) | The design rules every change is checked against, by `/design-review` and in CI |
| [design-review.md](ci-and-testing/design-review.md) | How the design review works, and how to swap each part |
| `sample-data/sources_06-05-25.json` | The task's sample of 273 scraped web sources: the source format, used for tests and the demo |
| `sample-data/day1_06-05-25.json`, `day2_07-05-25.json`, `day3_08-05-25.json` | The demo's three days. Days 1 and 2 are the sample, split once; day 3 is 51 business, tech, health, football and research pages from about 7 May 2025 ([fresh-sources-plan.md](../decisions/fresh-sources-plan.md)) |
| [agents/](agents/) | How coding agents work with this repo (issue tracker, triage labels, domain docs) |

## Layout

The layout follows [full-stack-fastapi-template](https://github.com/fastapi/full-stack-fastapi-template), cut down to what the docs call for so far: no deployment files, Traefik, JWT auth, email, Alembic or Playwright, and no database for the app yet.

| Path | What it holds |
| --- | --- |
| `backend/app/api/routes/` | The API's routes, listed in [architecture.md](architecture.md#3-backend-fastapi) |
| `backend/app/api/deps.py` | `get_current_user`, the one place access control lives. For now it trusts an `X-User-Id` header (stub login), and real auth replaces it later |
| `backend/app/models.py` | The data model. [data-model.md](data-model.md) is generated from it: run `uv run python -m scripts.gen_data_model_doc` after changing a model |
| `backend/app/store.py` | `UserStore` and `BriefingStore` interfaces, with file-backed and in-memory implementations. The App DB slots in here later |
| `backend/data/` | `users.json` (the two profiles from the brief) and `briefings/<user_id>/<YYYY-MM-DD>.md` |
| `backend/tests/` | Route, store-contract, OpenAPI and doc-freshness tests. `pytest` fails below 95% coverage |
| `rag/` | A separate project, the RAG pipeline: the Index and Generate pipelines and the `brief` command. It shares no code with `backend/` and meets it only in the App DB ([rag.md](rag/rag.md)) |
| `frontend/src/` | `api.ts` (typed client), `App.tsx`, `components.tsx` (login, profile, briefing list, Markdown view) |
| `fixtures/app-db/` | An example of the App DB's files, which `rag/` tests that it writes and `backend/` that it reads |
| `compose.yml` | The index's Postgres and Qdrant, for local use |
| `Makefile`, `scripts/dev.sh` | The local commands above. `dev.sh` starts and stops both servers together |
| `.env.example` | The settings the root `.env` can hold |
| `.github/workflows/ci.yml` | CI: `make check` (lint, type-check, tests) on every push and pull request |
| `.github/workflows/design-review.yml`, `.claude/skills/design-review/` | The design review: the CI job and the skill it runs |
