# Backend

How the FastAPI backend is organised, the conventions every change follows, how it is tested, and where each core backend decision stands. For the system as a whole, see [architecture.md](architecture.md). For the data itself, see [data-model.md](data-model.md). The pipeline and the `brief` command are a separate project with their own venv: see [pipeline.md](pipeline.md).

## Layout

The layout follows [full-stack-fastapi-template](https://github.com/fastapi/full-stack-fastapi-template), cut down to what the requirements need so far. It keeps the template's layout, its tooling (uv, ruff, mypy) and its `/api/v1` prefix. It leaves out deployment (Docker, Compose, Traefik, CI, the copier setup) and everything no requirement needs yet: JWT login, user management, email, Sentry, Postgres and Alembic, and the generated API client. Each comes back when a requirement needs it.

```
backend/
├── app/
│   ├── main.py              FastAPI app: title, OpenAPI URL, operation ids, the /api/v1 prefix
│   ├── core/config.py       Settings (pydantic-settings), read from the env and the repo-root .env
│   ├── models.py            Every Pydantic model: stored data, request bodies, responses, errors
│   ├── store.py             UserStore and BriefingStore interfaces, with file and in-memory versions
│   └── api/
│       ├── main.py          Registers each router
│       ├── deps.py          Dependencies: which store to use, and the current user (access control)
│       └── routes/          One router per resource: utils (health), login (stub), me
├── scripts/
│   └── gen_data_model_doc.py  Regenerates the generated parts of docs/data-model.md
├── tests/                   Mirrors app/; conftest.py holds the shared client and fixtures
├── data/                    Seed data for the demo: users.json and briefings/<user>/<date>.md
└── pyproject.toml           Dependencies (uv), ruff, mypy, pytest and coverage settings
```

## How a request flows

```mermaid
flowchart LR
    C["Client"] --> R["Route<br/>app/api/routes/*"]
    R --> CU["CurrentUser<br/>deps.get_current_user"]
    R --> SD["UserStoreDep / BriefingStoreDep<br/>deps.get_*_store"]
    CU --> SD
    SD --> P{{"UserStore · BriefingStore<br/>Protocols in store.py"}}
    P --> F["File stores<br/>today"]
    P --> M["In-memory stores<br/>tests"]
    P -.-> PG["Postgres stores<br/>App DB, later"]
    R -->|"returns Pydantic models"| C

    class C ui
    class R,CU,SD api
    class P,F,M,PG store
    classDef ui fill:#dbeafe,stroke:#1d4ed8,color:#0b1b3f
    classDef api fill:#dcfce7,stroke:#15803d,color:#052e16
    classDef store fill:#fef3c7,stroke:#b45309,color:#3b2005
    style PG stroke-dasharray: 5 5
```

A route gets the current user and a store through dependencies. It asks the store for data and returns a model. FastAPI checks the request against the request model, and filters the response through the return type.

## Conventions

Follow these when adding or changing backend code. Each has a reason, so break one only on purpose and write down why.

**Structure**

- **Routes are thin.** A route reads its inputs, calls a store, and turns "not found" into an HTTP status. Business rules go in models or stores, never in a route, and routes never touch files or a database directly.
- **One router per resource**, in `app/api/routes/<resource>.py`, with its own `prefix` and `tags`, and registered in `app/api/main.py`. Everything is served under `/api/v1`. A breaking change gets `/api/v2` instead of changing v1.
- **Dependencies are `Annotated` aliases** (`CurrentUser`, `UserStoreDep`, `BriefingStoreDep`). Routes never construct a store. `get_user_store` and `get_briefing_store` are the only place an implementation is chosen ([ADR 0005](adr/0005-storage-behind-interfaces.md)).
- **User data lives under `/me`** and always comes from `CurrentUser`, never from a user id in the URL or body ([ADR 0004](adr/0004-per-user-api-under-me.md)).

**Requests and responses**

- **The return annotation is the response model.** Return Pydantic models, not dicts. FastAPI validates the result against the annotation and drops any field the model doesn't declare, so a stored field can't leak by accident.
- **Validation lives on request models** (for example, `ProfileUpdate`), with limits as named constants (`MAX_INTERESTS`). Invalid input gets FastAPI's standard 422, and the stores trust what they're given.
- **Errors are `HTTPException`s** with `status.HTTP_*` constants. A store returns `None` for "not found", and the route chooses the status code. Every non-2xx a route can return is declared with `responses=` and `ErrorResponse`. The `/me` router declares 401 for all its routes.
- **Another user's data is a 404, not a 403**, so ids reveal nothing.
- **Docstrings are public.** A route's docstring becomes its description in `/docs`, and a model's docstring describes it in `/docs` and in [data-model.md](data-model.md). Write them for API users.
- **Operation ids are `<tag>-<function name>`** (`custom_generate_unique_id` in `main.py`), so a generated client gets stable names. Keep route function names unique within a tag.

**Runtime**

- **Routes are plain `def`, not `async def`.** The stores do blocking file I/O, and FastAPI runs sync routes in a thread pool, so they don't block the event loop. Switch to `async def` only when the whole call chain is async, for example an async Postgres driver. Never call blocking I/O inside `async def`.
- **One `Settings` object** (`app/core/config.py`) reads every setting from the environment or the repo-root `.env`. Nothing else reads `os.environ`. Secrets such as `OPENAI_API_KEY` come only from the environment, and `.env` is git-ignored.
- **No CORS.** In development, the Vite dev server forwards `/api` to the backend, so the browser sees one origin. Add `CORSMiddleware` with an explicit origin list only if the frontend is ever served from another origin.

**Code quality**

- **mypy strict** and **ruff** (lint and format) on `app`, `tests` and `scripts`. All must be clean.

## Adding an endpoint

1. Add or extend the models in `app/models.py`, each with a docstring.
2. Add the route to the resource's router. Depend on `CurrentUser` if it touches user data, and declare its error `responses`.
3. If it needs new storage, add the method to the `Protocol`, to every implementation, and to the contract tests in `tests/test_store.py`.
4. Write the route tests: the happy path, 401, 404, 422 and cross-user access, as relevant.
5. Regenerate the data model: `uv run python -m scripts.gen_data_model_doc`. `pytest` fails until you do.
6. Update the endpoint table in [architecture.md](architecture.md#3-backend-fastapi) and the frontend's types in `frontend/src/api.ts`.

## Testing

How the whole project is tested, frontend included, is in [testing.md](testing.md).

```bash
cd backend
uv run pytest                    # tests, plus the coverage floor (95%)
uv run ruff check . && uv run ruff format --check .
uv run mypy app tests scripts
```

| What | Where | How |
| --- | --- | --- |
| **Routes**: status codes, auth, per-user scoping, validation | `tests/api/routes/` | `TestClient`, with in-memory stores swapped in through `app.dependency_overrides` (the `client` fixture in `conftest.py`). A test that needs a special store overrides it, and the fixture clears overrides afterwards. |
| **Store contract**: every implementation behaves the same | `tests/test_store.py` | The same tests run against every implementation, through parametrised fixtures. A new store joins the params. File-only behaviour (unsafe ids, atomic writes) is tested separately. |
| **API contract**: the OpenAPI schema says what the code does | `tests/test_openapi.py` | Every route is under `/api/v1`, operation ids are unique, every `/me` route is protected and declares 401, and only `health` and `login` are public. |
| **Production wiring** | `test_me.py::test_production_wiring_serves_the_seed_data` | One test with no overrides, reading the real file stores and the seed data. |
| **Seed data** | `test_store.py::test_shipped_seed_data_is_valid` | The demo data loads, and every user has a briefing. |
| **Docs stay current** | `tests/test_data_model_doc.py` | `docs/data-model.md` matches the code, and every model has a docstring. |

Rules for tests:

- Tests never call the network and never write to `backend/data`. Files go in `tmp_path`.
- Every module is tested ([code-structure.md](../code-structure.md)). `pytest` fails if coverage of `app` and `scripts` drops below 95% (`[tool.coverage.report]` in `pyproject.toml`).
- Test names state the behaviour (`test_cannot_read_another_users_briefing`), using the terms in [CONTEXT.md](../CONTEXT.md).
- The pipeline is tested in its own project, with offline fakes and contract tests for each component ([pipeline.md](pipeline.md#testing)).

## Core backend decisions

Where each standard backend concern stands. **Decided** means it is built and tested. **Not yet** means it was deliberately left out, with the trigger that brings it in.

| Concern | Status | Decision |
| --- | --- | --- |
| Layout and tooling | Decided | full-stack-fastapi-template, cut down. uv, ruff, mypy strict, pytest ([Layout](#layout)) |
| Pipeline | Decided | Its own project in `pipeline/`, with its own venv and image. It meets the app only in the App DB, whose schema this project owns ([ADR 0006](adr/0006-pipeline-is-its-own-project.md)) |
| API versioning | Decided | Everything under `/api/v1`, and breaking changes go to a new prefix |
| Access control | Decided | All user routes under `/me`, one `CurrentUser` dependency ([ADR 0004](adr/0004-per-user-api-under-me.md)) |
| Authentication | Stub | `X-User-Id` header, declared as an OpenAPI API-key scheme. Real auth replaces `get_current_user` before anything is deployed |
| Persistence | Files now, Postgres planned | Behind `UserStore` and `BriefingStore`, with contract tests ([ADR 0005](adr/0005-storage-behind-interfaces.md)) |
| Data model | Decided | Pydantic models are the single definition, and the doc is generated from them ([data-model.md](data-model.md)) |
| Migrations | Not yet | Alembic, once the App DB exists |
| Validation | Decided | Request models with named limits, and FastAPI's 422 |
| Error format | Decided | `{"detail": "..."}` (`ErrorResponse`), declared on every route that can return it |
| API docs | Decided | `/docs`, `/redoc` and `/api/v1/openapi.json`, generated from the code. `test_openapi.py` keeps them honest |
| Configuration and secrets | Decided | One `Settings` class, from the env and a git-ignored `.env` |
| Sync or async | Decided | Sync `def` routes while I/O is blocking |
| CORS | Decided: none | Same-origin through the Vite proxy |
| Health | Liveness only | `GET /health`. Add a readiness check (can it reach the DB?) with the App DB |
| Paging | Not yet | `GET /me/briefings` returns everything. Add cursor paging before real history builds up |
| Logging and tracing | Not yet | Uvicorn's access log only. Add structured JSON logs with a request id once deployed. Pipeline metrics go to runs (`GET /runs`), not logs |
| Rate limiting | Not yet | Needed once real auth exists, and before any route can start an LLM call (`POST /me/briefings/regenerate`) |
| Frontend types | Hand-written | `frontend/src/api.ts`. Generate them from `openapi.json` once the API grows |
| CI | Not yet | It will run the commands above, with quiet logs, because the repo will be public |
| Deployment | Not yet | Docker, and serving the built frontend, come with deployment |
