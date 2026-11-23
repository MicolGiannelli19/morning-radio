# Step-by-step approach


In this document I plan to detail what my core decisions, tool choices and process as I go about creaating this project. This document should serve the process of sharing my thinking process with the ascessors as Serindipity AI and help them understand how I work as an engineneer

Each step is a short summary. The details live in the linked documents.

## Step 1 high Level plan 

I read the brief and the data, and wrote the requirements in the order I plan to build them. Backend and UI come first, as a walking skeleton that returns a placeholder briefing, so the app works end to end from day one. Each pipeline requirement after that replaces part of the placeholder with real output. Later I added an evaluation dashboard and two stretch goals: no repeats across briefings, and letting users see what retrieval found for them.

**Details:** [requirements.md](requirements.md), including my assumptions and the questions I sent to the team. "Requirement N" refers to that list.

## Step 2 defining the architecture, from high level to low level

I defined the high-level architecture first, then broke each part down. Each document lists what's decided, the requirements that part must meet, and the open decisions, with a proposal for each.

| Part | Document |
|---|---|
| The whole system on one page | [docs/architecture.md](../docs/architecture.md) |
| Where the pipelines run | [process-layout-options.md](process-layout-options.md) |
| The RAG pipeline as a whole | [rag-pipeline-options.md](rag-pipeline-options.md) |
| Index pipeline | [index-pipeline.md](index-pipeline.md) |
| Generate pipeline | [generate-pipeline.md](generate-pipeline.md) |
| Domain language | [CONTEXT.md](../CONTEXT.md) |
| Decisions that are hard to reverse | [docs/adr/](../docs/adr/) |

**The key decision: the pipeline runs as commands.** `brief index` and `brief generate --all` write briefings to the database, and the API only reads them. It is the simplest layout that keeps the pipeline apart from the API, and every later layout (a worker, a queue, managed jobs) adds to it rather than replacing it. [Why, and when I'd move on](process-layout-options.md#decision).

Later, when the real pipeline components began to need their own dependencies, I made the RAG pipeline its own project, `rag/`, next to `backend/`. The RAG pipeline sorts the data and the app serves it, so they share no code and meet only in the App DB. They are still not microservices: nothing calls the pipeline over the network. [ADR 0006](../docs/adr/0006-pipeline-is-its-own-project.md).

## Step 3 walking skeleton: backend and frontend

I built Requirements 1 and 2 as a walking skeleton. FastAPI serves placeholder Markdown briefings, a React frontend shows them, and users can edit their profile on its own page. The pipeline will later replace the placeholders without changing the API.

The main decisions:

- **Start from full-stack-fastapi-template, cut down** to what the requirements need. See [backend.md](../docs/backend.md#layout).
- **Every user route is under `/me`,** with access control in one dependency and a stub login for now. See [ADR 0004](../docs/adr/0004-per-user-api-under-me.md).
- **Storage sits behind interfaces, with files first.** Postgres will be one more implementation that passes the same contract tests. See [ADR 0005](../docs/adr/0005-storage-behind-interfaces.md).
- **The Pydantic models are the data model,** and their reference is generated so it can't drift. See [data-model.md](../docs/data-model.md).
- **Every module is tested,** and `pytest` enforces coverage and keeps the docs current. See [backend.md](../docs/backend.md#testing).

| To find | Look in |
|---|---|
| How to run it | [README](../README.md#running-the-program) |
| Endpoints and screens, and what's built | [architecture.md, sections 3–4](../docs/architecture.md#3-backend-fastapi) |
| Backend conventions and the status of each concern | [backend.md](../docs/backend.md) |
| What's still missing | [backend.md, Core backend decisions](../docs/backend.md#core-backend-decisions) and [architecture.md, Open questions](../docs/architecture.md#open-questions) |

## Step 4 designing the data model for scale

With the skeleton working on files, I designed the App DB that will replace them, sized for 1M users rather than the two sample profiles. It isn't built yet. The file stores keep working until the Postgres stores pass the same contract tests.

The main decisions:

- **Postgres 18 with SQLAlchemy 2.0 and Alembic.** The row types stay inside the store module, so the API models don't change. See [data-model.md](../docs/data-model.md#postgres-18-with-sqlalchemy-and-alembic).
- **Interests are shared rows, linked to each profile,** so users with the same interest can later share retrieval and caching. When two interests count as the same is still open (MIC-47).
- **One briefing per user per day,** enforced by a unique rule, so re-running Generate replaces the day's briefing instead of adding one.
- **Citations are rows,** each copying its source's URL, title and date. They are the Briefing history that the no-repeat goal needs (Requirement 12), and they keep a past briefing readable after its sources expire.
- **Briefings are stored as rendered Markdown in Postgres, not in S3,** partitioned by day and kept for one month, so each night the expired day is dropped in one step instead of deleting millions of rows. I researched the options and tested them on a local Postgres 18. The result is about 8 GB a day at 1M users, which one server holds easily. A 5 KB object per briefing suits S3 poorly, and it would lose the single transaction that saves a briefing with its citations.

| To find | Look in |
|---|---|
| The schema and the reasons for it | [data-model.md](../docs/data-model.md#app-db-schema-decided-not-built-yet) |
| The storage research, the numbers and what would change the decision | [briefing-storage-options.md](briefing-storage-options.md) |
| What's still open | [data-model.md, Still open](../docs/data-model.md#still-open) |

## Step 5 the high-level steps of ingestion and retrieval

Before building the real pipeline, I designed the high-level structure of its two halves: the steps each one takes, in order, and what each step owns. Ingestion turns raw web pages into searchable records once per source. Retrieval turns one user's profile into the short list of sources their briefing is written from.

| Pipeline | Document |
|---|---|
| Ingestion (the Index pipeline) | [docs/ingestion.md](../docs/ingestion.md) |
| Retrieval (the first half of Generate) | [docs/retrieval.md](../docs/retrieval.md) |
