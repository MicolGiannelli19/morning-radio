# Testing

`make check` runs every project's lint, type-check and tests. CI runs it on every pull request and push to `main`. It needs Docker for the real-store tests, but no key.

## Run

```bash
cd backend && uv run pytest && uv run ruff check . && uv run mypy app tests scripts
cd rag && uv run pytest && uv run ruff check . && uv run mypy rag brief eval tests
cd frontend && npm test && npm run build      # build also type-checks
```

Each Python project fails below 95% coverage.

## Principles

- **Every module is tested**, through its public interface, and test names state the behaviour.
- **Offline.** No network, except Postgres and Qdrant on this machine, in databases of their own. Files go in `tmp_path`.
- **One contract suite per interface.** Every implementation of a store, embedder or writer runs the same tests, so a new one must pass them unchanged.
- **Tests keep docs honest.** `pytest` fails if `docs/data-model.md` or the OpenAPI schema drift from the code, or if a notebook no longer runs. `rag/tests/test_boundaries.py` enforces the import rules between `rag`, the `brief` and `eval` commands, and the app.

Where each area is tested: [backend.md](../backend.md#testing) and [rag.md](../rag/rag.md#testing).
