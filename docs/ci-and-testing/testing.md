# Testing

How morning-brief is tested today. The per-file test tables are in [backend.md](../backend.md#testing) and [rag.md](../rag/rag.md#testing).

## Run

`make check` from the repo root runs everything below. It needs Docker, because it starts Postgres and Qdrant for the tests of the real stores (`make stores`). CI runs it on every pull request and every push to `main` ([ci.yml](../../.github/workflows/ci.yml)). One project at a time:

```bash
cd backend && uv run pytest && uv run ruff check . && uv run ruff format --check . && uv run mypy app tests scripts
cd rag && uv run pytest && uv run ruff check . && uv run ruff format --check . && uv run mypy rag brief tests
cd frontend && npm test && npm run build      # build also type-checks
```

**Coverage:** `uv run pytest` prints each project's coverage report, with the lines that are missed. The minimum each enforces is set in its `pyproject.toml` (`[tool.coverage.report]`).

**Tickets:** testing work is tracked with each feature in the [Morning Briefing project in Linear](https://linear.app/micla-taskflow/project/morning-briefing-7c7b707e0eee).

## Principles

- **Every module is tested.**
- **Offline and repeatable.** No test calls the network, except the tests of the real stores, which use Postgres and Qdrant on this machine. Those make a database and collections of their own, never touch the ones in `.env`, and are skipped where the stores aren't running. `make check` doesn't let them be skipped. Route tests use in-memory stores through `app.dependency_overrides`, files go in `tmp_path`, and nothing writes to `backend/data`.
- **Swappable components share a contract suite.** The same store tests run against every implementation (in-memory and file in the app, in-memory, Postgres and Qdrant in the RAG pipeline). A new store must pass them unchanged ([ADR 0005](../adr/0005-storage-behind-interfaces.md)).
- **Test behaviour, through the public surface.** Route tests go through HTTP, and test names state the behaviour (`test_cannot_read_another_users_briefing`).
- **Tests keep docs and contracts honest.** `pytest` fails if the data-model doc, the OpenAPI schema, the frontend's profile limits or a notebook's outputs drift from the code.

## What is tested

| Area | Where | What |
| --- | --- | --- |
| Routes | `backend/tests/api/routes/` | Status codes, auth, per-user scoping, cross-user access, profile validation |
| Store contract | `backend/tests/test_store.py` | Memory and file stores behave the same. File stores never open unsafe ids, and write atomically |
| API contract | `backend/tests/test_openapi.py` | Every route is under `/api/v1`, `/me` routes are protected and declare 401, operation ids are unique |
| Wiring and seed data | `test_me.py`, `test_store.py` | The real file stores serve the seed data, and the seed data is valid |
| Settings | `backend/tests/test_config.py` | `.env` is read from the repo root wherever the server starts |
| Docs | `backend/tests/test_data_model_doc.py` | `docs/data-model.md` matches the models, and every model has a docstring |
| Index stages | `rag/tests/index/` | Each stage through its interface, and a whole run over a small sources file: counts, statuses, running twice, and running again with a new cleaner version |
| Fixture sources | `rag/tests/index/test_cases.py` | Each source in `fixtures/index/cases.json` is cleaned as expected and ends with its status and date |
| Whole sample | `rag/tests/index/test_sample.py` | Duplicate URLs, a second run, and the hardest PDFs. Skipped where `sample-data/` is missing |
| Source checks | `rag/tests/index/checks/` | Each check on its own, how results become a status, and that `checks.toml` matches the checks |
| Shared records | `rag/tests/test_models.py` | A status is written with its reason, and a check result says why unless it passed |
| Failures and retries | `rag/tests/index/test_failing_sources.py`, `rag/tests/index/test_retries.py`, `rag/tests/index/test_window.py`, `rag/tests/test_failures.py` | A component that breaks at any stage fails one source, and a refused key stops the run. A failed source is tried again, dies, is re-queued and expires, and every store of failed sources (in memory and Postgres) behaves the same |
| Embedder contract | `rag/tests/test_embed.py` | One unit-length vector per text, the same every time, from the fake and from OpenAI's against a made-up server |
| Generate steps | `rag/tests/generate/` | Nothing excluded or outside the window is retrieved, every writer passes one contract, and the Markdown holds no unknown citation or made-up link |
| App DB contract | `rag/tests/brief/test_app_db.py`, `backend/tests/test_store.py` | What `brief` writes is the example in `fixtures/app-db/`, and the backend reads it |
| Index store contract | `rag/tests/test_stores.py`, `rag/tests/index/test_runs.py` | Every source-record, vector and run store behaves the same, including search by window and region |
| Index DB schema | `rag/tests/test_postgres.py` | Migrations apply once, all or nothing, and sources are filed by published week |
| Cut-off runs | `rag/tests/index/test_interrupted.py` | A source cut off between the two stores isn't indexed, and the next run settles it |
| `brief` command | `rag/tests/brief/` | Printed counts, the saved run record and briefings, the clock options, one user failing, settings, and runs against the real stores |
| Notebooks | `rag/tests/test_notebooks.py` | Each notebook runs, and its saved values match the code. Cells tagged `live` call the real models, so they are left out |
| Boundaries | `rag/tests/test_boundaries.py` | The `rag` package never imports `brief`, nothing in `rag/` imports the app, only the store implementations import a database client, and LangChain stays inside implementations |
| Frontend API client | `frontend/src/api.test.ts` | Headers, path encoding, errors |
| Frontend components | `frontend/src/components.test.tsx` | Markdown rendering (citations, links, no raw HTML), profile editing |
| Frontend app | `frontend/src/App.test.tsx` | Sign-in, history, switching briefings, sign-out, backend errors |
