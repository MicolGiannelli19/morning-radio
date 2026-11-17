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
