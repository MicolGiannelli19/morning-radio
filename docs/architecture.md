# Architecture

How the system fits together today. It still describes the morning-brief news pipeline. Each epic in [requirements.md](../decisions/requirements.md) updates it.

## 1. System

```mermaid
flowchart LR
    SRC[/"Sources"/] --> IP["Index pipeline"]
    IP --> IDB[("Index DB · Postgres")]
    IP --> VEC[("Vectors · Qdrant")]
    IDB & VEC --> GP["Generate pipeline"]
    DB[("App DB")] -->|profiles| GP
    GP -->|briefings| DB
    IP & GP <--> LLM["OpenAI"]
    UI["Frontend"] --> API["FastAPI"] --> DB
```

- **Index** runs once per source, as the `brief index` command: load → clean → date → enrich → chunk and embed → group → store. Each source is checked by the checks package and ends with one status ([ADR 0003](adr/0003-checks-package.md)).
- **Generate** runs once per user, as `brief generate`: retrieve (one query per interest) → write → render and check. It never touches the database itself.
- **`brief`** (in `rag/`) is the only bridge between the pipeline and the App DB. The app (`backend/`) and the pipeline share no code ([ADR 0006](adr/0006-pipeline-is-its-own-project.md)).
- **`eval`** (in `rag/`) runs one stage over a labelled set and prints its scores and outputs. Nothing is stored yet.
- **Storage:** source records in Postgres and vectors in Qdrant ([ADR 0001](adr/0001-postgres-records-qdrant-vectors.md)), profiles and briefings in files for now ([ADR 0005](adr/0005-storage-behind-interfaces.md)).

## 2. Decided

- Every component sits behind an interface with an offline fake. LangChain is used only inside them ([ADR 0007](adr/0007-langchain-inside-interfaces.md)).
- Work per source happens once, in Index. Work per user is proportional to that user.
- Shows are generated ahead of time: the API only reads, and never starts a pipeline run.
- Every run takes an `as_of` date (the real UTC date in production). Dates come from rules first and the LLM last, and are never guessed.
- Models: `gpt-5.6-luna` and an OpenAI embedding model.

## 3. Backend (FastAPI)

Every user route is under `/me` and scoped to the current user ([ADR 0004](adr/0004-per-user-api-under-me.md)). Conventions are in [backend.md](backend.md).

| Endpoint | What it does |
|---|---|
| `GET /health` | Liveness check |
| `GET /login/users` | Stub login: who you can sign in as |
| `GET /me` | The current user and their profile |
| `PUT /me/profile` | Edit the profile |
| `GET /me/briefings` | Past briefings (not paged) |
| `GET /me/briefings/latest` | Today's briefing, as Markdown |
| `GET /me/briefings/:id` | One past briefing |

## 4. Frontend

React, Vite and TypeScript: pick a user, read today's briefing and past ones, edit the profile. Briefing Markdown is rendered without raw HTML, because it quotes scraped pages.
