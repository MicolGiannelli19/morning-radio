# Step-by-step approach


In this document I plan to detail what my core decisions, tool choices and process as I go about creaating this project. This document should serve the process of sharing my thinking process with the ascessors as Serindipity AI and help them understand how I work as an engineneer


## Step 1 high Level plan 

I started by dissecting what was asked of me in the project and prepared a first set of requirements. After a second pass over the brief and the data, I added date filtering, relevance ranking, briefing generation, the testing skill, delivery and an evaluation dashboard. Later I added two stretch goals: no repeats across briefings, and letting users see what retrieval found for them.

**The requirements are in [requirements.md](requirements.md).** They are listed in the order I plan to build them. Backend and UI come first as a walking skeleton: a FastAPI endpoint that returns a placeholder briefing, and a minimal UI that shows it. That gives an end-to-end app from day one, and each pipeline requirement after it replaces part of the placeholder with real output. "Requirement N" in this document refers to that list. The assumptions I made and the open questions I sent to the team are in the same document.

## Step 2 defining the architecture, from high level to low level

With the requirements in place, I first defined the high-level architecture. Then I broke each part of it down into its own lower-level design.

**The high-level architecture is in [docs/architecture.md](../docs/architecture.md).** It is one page. It has a diagram of the whole system, of the RAG pipeline, of the backend endpoints and of the frontend actions, a description of each service and what it owns, and lists of what's decided and what's open. The system splits into these parts:

- **Index pipeline:** turns raw sources into a searchable store.
- **Generate pipeline:** turns one profile plus that store into a cited briefing.
- **Backend:** FastAPI, serving stored briefings to each user.
- **Frontend:** reading briefings and editing a profile.
- **Storage:** a vector store for sources, and Postgres for the app's data.

I then broke each part down in the order below. Each document lists what is already decided, the requirements that part must meet, and the decisions still open, with a proposal for each:

| Part | What I worked out | Document |
|---|---|---|
| Where the pipelines run | Commands, workers, a queue or managed jobs, compared and decided (2.1 below) | [process-layout-options.md](process-layout-options.md) |
| The RAG pipeline as a whole | Measurements of the sample data, designing for scale, and options for storage, vector search, cleaning, dating, retrieval, generation and frameworks, ending in a recommended pipeline | [rag-pipeline-options.md](rag-pipeline-options.md) |
| Index pipeline | Input and output, requirements I1–I12, and open decisions on storage, duplicates, cleaning, dates, enrichment and embeddings | [index-pipeline.md](index-pipeline.md) |
| Generate pipeline | Input and output, measured timings, requirements G1–G13, and open decisions on schedule, retrieval, the briefing format, failures, evaluation, and cadence and repeats | [generate-pipeline.md](generate-pipeline.md) |
| Backend and frontend | Proposed endpoints, all under `/me` so each user only reaches their own data, and the user's actions | [docs/architecture.md](../docs/architecture.md) sections 3–4 |
| Domain language | The terms used across code and docs: User, Profile, Interest, Cadence, Briefing, Briefing history | [CONTEXT.md](../CONTEXT.md) |

### 2.1 Where the pipelines run (process layout)

The first part I broke down was where the slow parts of the pipeline run relative to the FastAPI app. The app has three workloads with very different shapes:

- **Indexing the sources** (clean, date, embed) depends only on the sources file, runs when that file changes and takes minutes.
- **Generating a briefing** needs one profile plus the index, runs once per user and takes seconds to minutes. It is also the step that costs money.
- **Serving** (login, reading briefings, editing a profile) only needs the database and has to answer in milliseconds.

I considered eight layouts, from running everything inside the API to a separate pipeline microservice. Each one is drawn and compared in [process-layout-options.md](process-layout-options.md).

**Decision: start with B1, the pipeline runs as commands.** `brief index` and `brief generate --all` run in the backend image and write briefings to the database. The API only reads them. My aim is to keep the first version as simple as possible and add to it once there is a reason to.

- **Nothing in the first version of the UI starts a generation.** Regenerating after a profile edit is a stretch goal, so there is nothing for a background worker to listen for yet.
- **Indexing is an explicit command.** It doesn't run automatically when the app starts, because that would make startup take minutes and spend money on embeddings without saying so. A `make demo` target runs index, then generate, then serve, so there is still a one-command way to see the whole thing.
- **Nothing is scheduled.** The input is one fixed file dated 06/05/25, so a daily run would produce nearly the same briefings every day and pay for each one. In production, `brief generate --all` would run daily, and I've noted that we'll need a scheduler later.
- **The pipeline is its own package that never imports FastAPI or the app's database models.** It takes a profile and the index and returns a briefing. The `brief` command saves that briefing to the database. This keeps the pipeline testable without a database and lets each part be swapped, and it is what makes the later steps below additions rather than rewrites.

**Rejected for now:**

- **A, inside the API (`BackgroundTasks`):** a restart loses a run in progress without any error, and slow LLM calls tie up the API's workers.
- **C, a pipeline microservice:** adds service-to-service authentication, an API contract, retries and a second deployment, all for two users.
- **D, a workflow orchestrator:** too heavy for a single sources file.
- **F, precomputing at build time:** briefings would be fixed, so profile edits would change nothing.

**When I'd move on from B1:**

- **B2, a worker service that picks up `pending` briefings from the database,** once a Regenerate or "Generate for everyone" button exists. It is a loop around the same `generate` function, so it adds to B1 without changing it.
- **B3, a task queue, or E, managed cloud jobs,** once there are enough users or regenerations to need retries, several workers or a schedule.
- **D, an orchestrator for indexing,** if the scraper (Requirement 10) is built.
- **C, a microservice,** only if a second system needs the pipeline.

## Step 3 walking skeleton: backend and frontend

With the architecture defined, I built Requirements 1 and 2 as a walking skeleton: a FastAPI backend that serves placeholder Markdown briefings, and a React frontend that shows them. Each pipeline requirement after this replaces placeholder data with real output, without changing the API. How to run it and the file layout are in the [README](../README.md#running-the-program).

### 3.1 What I built

- **Backend:** `GET /api/v1/health`, `GET /api/v1/me`, `GET /api/v1/me/briefings`, `GET /api/v1/me/briefings/latest` and `GET /api/v1/me/briefings/{id}`, plus `GET /api/v1/login/users` for the stub login screen.
- **Frontend:** pick a user, see your profile, read your newest briefing, browse and open past ones, and open cited sources in a new tab.
- **Tests:** 28 backend tests (pytest) and 11 frontend tests (Vitest and Testing Library). They cover the routes, the per-user scoping, the file store, the seed data, the API client, the Markdown rendering and the main UI flows. Ruff, mypy and the TypeScript build are clean.

### 3.2 Decisions

- **Start from [full-stack-fastapi-template](https://github.com/fastapi/full-stack-fastapi-template), cut down to what the docs call for.** I kept its layout (`app/api/routes`, `app/core/config.py`, `app/api/deps.py`), its tooling (uv, ruff, mypy, Vite, React, TypeScript) and its `/api/v1` prefix. I left out everything for deployment (Docker, Compose, Traefik, CI workflows, the copier setup) and everything the requirements don't need yet: JWT login, user management, email, Sentry, Postgres and Alembic, the generated API client, the UI component library, the router and Playwright. Each can come back when a requirement needs it.
- **Files instead of Postgres, behind an interface.** The routes only see `UserStore` and `BriefingStore` ([backend/app/store.py](../backend/app/store.py)). For now they read `backend/data/users.json` and `backend/data/briefings/<user_id>/<YYYY-MM-DD>.md`, and tests use in-memory versions. That makes the skeleton runnable with nothing but uv and Node, and Postgres becomes one more implementation of the same two interfaces. The file store reads the disk on every request, so it is not meant for scale.
- **Stub login in one place.** `get_current_user` ([backend/app/api/deps.py](../backend/app/api/deps.py)) reads an `X-User-Id` header and rejects unknown users. Every `/me` route depends on it, so a user only ever reaches their own data, and real auth replaces that one function. Until then anyone can name any user, so this must not be exposed beyond a local demo.
- **The frontend talks to one origin.** The Vite dev server forwards `/api` to FastAPI, so the backend needs no CORS setup.
- **Briefing Markdown is untrusted.** The writer will quote scraped web pages, so the frontend renders Markdown without raw HTML, and the file store only opens files whose name is a date. Both have tests.
- **Placeholders are labelled as placeholders.** The seed briefings say they come from the walking skeleton and cite `example.com`, so no invented news can be mistaken for output.

### 3.3 What is still missing

From the routes and screens in [docs/architecture.md](../docs/architecture.md):

- **Editing position and location.** Interests can be edited (see 3.4); the rest of `PUT /me/profile` is not built.
- **`GET /runs`** and the evaluation dashboard (Requirement 9).
- **Citations and the profile snapshot (G7) in the briefing response.** The response has the Markdown, id, date and headline. Citations are only inside the Markdown for now. Both arrive with the Generate pipeline and the `briefing_citation` rows.
- **The App DB.** The Postgres versions of `UserStore` and `BriefingStore`, the schema (User, Profile, Briefing, `briefing_citation`, Run) and migrations.
- **Real auth.** Replaces the `X-User-Id` header in `get_current_user`.
- **Later routes:** `PUT /me/cadence` and `POST /me/briefings/regenerate`, which needs B2 or B3.

Needed before this serves many users:

- **Briefing ids.** The id is the date, so a user can only have one briefing a day. Ids become opaque once briefings live in the database.
- **Paging.** `GET /me/briefings` returns the whole history. A daily user builds up hundreds of briefings a year, so the list needs paging.
- **Deep links.** The frontend keeps the signed-in user and the open briefing in memory. A refresh signs you out, and a past briefing has no URL of its own. A router fixes both once there are more screens.
- **Serving the built frontend.** Only the dev setup exists. Serving `frontend/dist` (from FastAPI or a CDN) is deferred along with deployment.

The rest of the system:

- **The `brief` CLI and the pipelines** (Requirements 3–7): `brief index`, `brief generate --all` and `make demo`. Until they exist, every briefing is a placeholder file.
- **The testing skill** (Requirement 8). `GET /health` and the `/me` routes are already in place for it.
- **Requirements 10–13**, as planned in [requirements.md](requirements.md).

### 3.4 Editing interests

- **What:** `PUT /api/v1/me/profile/interests` and a separate Profile page (`#/profile`) to add and remove interest tags, then save or discard.
- **Interests only, not the whole `PUT /me/profile`.** Interests drive retrieval, so they are what users need to change; position and location can follow on the same pattern.
- **Limits on the server:** at most 20 interests of up to 80 characters each, trimmed, repeats dropped ignoring case. Each interest is a retrieval per briefing, so an uncapped list would grow the cost of every run.
- **The file store rewrites `users.json` atomically.** It is not safe with concurrent writers; the Postgres store replaces it with a row update.
- **UI:** the briefing sits in its own framed card, and the UI uses square corners throughout.
