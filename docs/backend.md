# Backend

The FastAPI app in `backend/`: its layout, the rules every change follows, and what is deliberately not built yet. The data is in [data-model.md](data-model.md). The RAG pipeline is a separate project: [rag.md](rag/rag.md).

## Layout

A cut-down [full-stack-fastapi-template](https://github.com/fastapi/full-stack-fastapi-template) (uv, ruff, mypy, `/api/v1`).

```
backend/
├── app/
│   ├── main.py          the app and the /api/v1 prefix
│   ├── core/config.py   Settings, from the env and the repo-root .env
│   ├── models.py        every Pydantic model
│   ├── store.py         UserStore and BriefingStore: Protocols, file and in-memory versions
│   └── api/
│       ├── deps.py      which store to use, and the current user
│       └── routes/      one router per resource: utils, login (stub), me
├── scripts/gen_data_model_doc.py
├── tests/               mirrors app/
└── data/                demo seed data
```

## Conventions

- **Routes are thin**: read inputs, call a store, map "not found" to a status. No business rules or I/O in routes.
- **Stores are chosen only in `deps.py`**, injected as `Annotated` dependencies ([ADR 0005](adr/0005-storage-behind-interfaces.md)).
- **User data lives under `/me`** and comes from `CurrentUser`, never from an id in the request ([ADR 0004](adr/0004-per-user-api-under-me.md)). Another user's data is a 404.
- **Return Pydantic models**, so undeclared fields never leak. Validate on request models, with limits as named constants.
- **Errors are `HTTPException`s**, declared with `responses=` and `ErrorResponse`.
- **Docstrings are public**: they become `/docs` and [data-model.md](data-model.md).
- **Sync `def` routes** while the stores do blocking I/O.
- **Settings only through `Settings`**. Secrets come from the environment.

## Adding an endpoint

1. Models in `app/models.py`, with docstrings.
2. The route, depending on `CurrentUser` if it touches user data.
3. New storage: add it to the Protocol, every store, and the contract tests in `tests/test_store.py`.
4. Route tests: the happy path, plus 401, 404, 422 and cross-user access as relevant.
5. `uv run python -m scripts.gen_data_model_doc` (`pytest` fails until you do).
6. Update `frontend/src/api.ts`.

## Testing

```bash
cd backend
uv run pytest        # with a 95% coverage floor
uv run ruff check . && uv run ruff format --check .
uv run mypy app tests scripts
```

- Route tests use `TestClient` with in-memory stores (`conftest.py`). Every store runs the same contract tests. `test_openapi.py` checks every `/me` route is protected.
- No network, and no writes to `backend/data`: files go in `tmp_path`.
- Test names state the behaviour, in the terms of [CONTEXT.md](../CONTEXT.md).

## Core backend decisions

Not built yet, and what brings each one in:

| Concern | Now | When |
| --- | --- | --- |
| Authentication | `X-User-Id` stub | Before anything is deployed |
| Persistence | Files | Postgres with Alembic, when the App DB is built |
| Paging | None | Before real history builds up |
| Health | Liveness only | Readiness with the App DB |
| Logging | Uvicorn access log | Structured logs once deployed |
| Rate limiting | None | With real auth, or any route that calls an LLM |
| Frontend types | Hand-written | Generated from OpenAPI once the API grows |
| Deployment | None | Docker, and serving the built frontend |
