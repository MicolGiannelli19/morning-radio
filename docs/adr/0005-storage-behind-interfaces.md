# 0005: App storage sits behind interfaces, with files first and shared contract tests

**Status:** Accepted, 18 Nov 2026

## Context

The app's data (Users, Profiles, Briefings) will live in Postgres (the App DB). But the walking skeleton had to run with nothing more than `uv` and Node, before the Generate pipeline or the database exists. The project also asks that every component can be swapped and that every module is tested ([code-structure.md](../../code-structure.md)).

Options considered:

- **Postgres from day one, via SQLModel, as the full-stack-fastapi-template does.** It is the end state, but it needs Docker and migrations before there is any real data, and routes would work directly on ORM rows.
- **Files read straight from the routes.** Simplest, but replacing them would touch every route.
- **Interfaces with file-backed stores first.** Routes depend on two `Protocol`s, and Postgres is added later as one more implementation.

## Decision

- Routes depend only on **`UserStore`** and **`BriefingStore`** (`backend/app/store.py`), injected through FastAPI dependencies (`get_user_store` and `get_briefing_store` in `deps.py`). Those two functions are the only place that picks an implementation.
- The stores return the **Pydantic models** from `app/models.py`, never rows or file contents ([data-model.md](../data-model.md)).
- The walking skeleton uses **file stores** (`users.json` plus one Markdown file per briefing). Tests use **in-memory stores**, swapped in with `app.dependency_overrides`.
- One **contract test suite** (`backend/tests/test_store.py`) runs against every implementation. A new store, such as Postgres, is added to its fixture params and must pass unchanged. This follows the Index stores ([ADR 0001](0001-postgres-records-qdrant-vectors.md)).

## Consequences

- Moving to the App DB means a `PostgresUserStore` and `PostgresBriefingStore` that pass the contract tests, and a change to the two wiring functions. No route or route test changes.
- The file stores read the disk on every request and rewrite `users.json` whole, so they can't take concurrent writers or many users. They are for the demo only.
- The interfaces only cover what routes need today. Paging, citations and runs will widen them, and each widening updates every implementation and the contract tests.
