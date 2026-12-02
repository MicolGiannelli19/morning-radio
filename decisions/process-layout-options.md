# Process layout options

Where the slow pipeline jobs run relative to the FastAPI app. **Decided: B1, commands** (see [Decision](#decision)); the options compared are below it.

The app has three workloads:

| Job | Depends on | How often | Speed |
|---|---|---|---|
| Index the sources (clean, date, embed) | incoming sources only (the sample file for now) | for now when the file changes; at scale continuously, as sources arrive | minutes for the sample; per source at scale |
| Generate a briefing | one profile plus the index | per user, per run | about 15–20 s per user (measured, see below), costs money |
| Serve (login, read, edit profile) | the database | constantly | milliseconds |

## Decision

**Start with B1: the pipeline runs as commands.** `brief index` and `brief generate --all` run in their own RAG image and write briefings to the database. The API only reads them. The aim is to keep the first version as simple as possible and add to it once there is a reason to.

- **Nothing in the first UI starts a generation.** Regenerating after a profile edit is a stretch goal, so there is nothing yet for a background worker to listen for.
- **Indexing is an explicit command.** It doesn't run when the app starts, because that would make startup take minutes and spend money on embeddings without saying so. `make demo` runs index, then generate, then serve, so the whole thing is still one command.
- **Nothing is scheduled.** The input is one fixed file dated 06/05/25, so a daily run would pay for nearly the same briefings every day. In production, `brief generate --all` runs daily from a scheduler.
- **The pipeline is its own package that never imports FastAPI or the app's database models.** It takes a profile and the index and returns a briefing, and the `brief` command saves it. That keeps the pipeline testable without a database, and it is what makes each later layout an addition rather than a rewrite.
- **Revisited on 20 Nov 2026: the pipeline is now its own project.** It was a package inside the backend project, and the commands ran in the backend image. The real pipeline needs dependencies the API doesn't (the OpenAI SDK, the Qdrant client), so `rag/` (called `pipeline/` until 23 Nov 2026) became a separate uv project with its own venv and image. It meets the app only in the App DB. This is still B1 and still not a microservice: nothing calls the pipeline over the network ([ADR 0006](../docs/adr/0006-pipeline-is-its-own-project.md)).

**Rejected for now:** A, inside the API (a restart silently loses a run, and slow LLM calls tie up API workers). C, a microservice (service auth, an API contract, retries and a second deployment, for no current need). D, an orchestrator (too heavy for one sources file). F, precomputing at build time (profile edits would change nothing).

**When to move on from B1:**

- **B2, a worker picking up `pending` briefings from the database**, once a Regenerate or "Generate for everyone" button exists.
- **B3, a task queue, or E, managed cloud jobs**, once there are enough users or regenerations to need retries, several workers or a schedule.
- **D, an orchestrator for indexing**, if the scraper (Requirement 10) is built.
- **C, a microservice**, only if a second system needs the pipeline.

### How long a briefing takes

Chunking and embedding the sources happen when sources are indexed, so generating a briefing only has to embed the profile's queries, search the index and call the LLM. I timed each step against the real API on 17/11/2026, using the Healthcare Policy Analyst profile and real sources from `sources_06-05-25.json`. Each setting was run once (the query embedding three times), so treat the numbers as a rough guide, not a benchmark.

| Step | What it does | Measured | Share of the total |
|---|---|---|---|
| Embed the profile's queries | 6 interests in one `text-embedding-3-small` call | 0.2–0.5 s (2.3 s on the first, cold call) | under 3% |
| Search the index | 6 queries against 4,000 chunks, cosine similarity in numpy | about 1.5 ms | negligible |
| Write the briefing | one `gpt-5.6-luna` call with 8 sources (about 9k input tokens) | 14–15 s; first text after 2–3 s | over 95% |
| | the same with 20 sources (about 22k input tokens) | 14–18 s; first text after 1–2 s | |
| Optional: summarise each source first | 8 `gpt-5.6-luna` calls run in parallel | about 4 s, added before the write step | |

What this means:

- **The LLM call is almost all of the time.** Embedding and search together take under half a second. A pgvector search at this size should also take milliseconds (not measured).
- **The length of the output matters more than the length of the input.** Going from 9k to 22k input tokens barely changed the time. The model wrote roughly 1,500–2,300 output tokens at about 120–150 tokens per second. A shorter briefing is the main way to make it faster. Setting reasoning effort to `low` made little difference, because the model used only about 50–130 reasoning tokens either way.
- **Expect about 15–20 s for each user, or about 20–25 s if each source is summarised first or the results are reranked by the LLM.** For both users run one after the other, `brief generate --all` takes under a minute.

What this means for the layout:

- **Generating inside a request isn't an option.** A 15–20 s request would hold an API worker for the whole time and come close to typical proxy timeouts. That is another reason to rule out A.
- **B1 is a starting point, not the target.** The product has to serve many users, not the two in the sample. Run one after another, 1,000 users would take about 5 hours, and 10,000 users about 56 hours of LLM time a day. Generation has to fan out to many workers in parallel (B3 or E) or go through OpenAI's Batch API overnight, which is 50% cheaper and returns within 24 hours. Indexing becomes a worker fed by a queue of incoming sources. B1 stays the first build step because B3 and E are loops around the same `generate` and `index` functions. See "Designing for scale" in [rag-pipeline-options.md](rag-pipeline-options.md).
- **B2's Regenerate button would need a progress state.** The UI would poll for about 20 s, or stream the text from the first token (1–3 s) if live output is wanted later.

Every diagram uses the same names: **UI**, **API**, **DB** (the app's Postgres), **Index** (the vector store of sources) and **OpenAI**. Solid arrows are calls or reads and writes; dotted arrows are triggers. Colours mark the kind of component:

```mermaid
flowchart LR
    L1["Frontend"]:::ui
    L2["App API"]:::api
    L3["Pipeline / worker"]:::pipe
    L4[("POSTGRES relational")]:::store
    L4b[("VECTOR STORE")]:::vector
    L4c[/"File / cache"/]:::file
    L5[["Queue"]]:::queue
    L6(["Trigger"]):::trigger
    L7["External service"]:::ext
    classDef ui fill:#dbeafe,stroke:#1d4ed8,color:#0b1b3f
    classDef api fill:#dcfce7,stroke:#15803d,color:#052e16
    classDef pipe fill:#ede9fe,stroke:#6d28d9,color:#2e1065
    classDef store fill:#fef3c7,stroke:#b45309,color:#3b2005
    classDef vector fill:#ccfbf1,stroke:#0f766e,stroke-width:3px,color:#042f2e
    classDef file fill:#f5f5f4,stroke:#78716c,color:#1c1917
    classDef queue fill:#ffedd5,stroke:#c2410c,color:#431407
    classDef trigger fill:#fce7f3,stroke:#be185d,color:#500724
    classDef ext fill:#e5e7eb,stroke:#4b5563,color:#111827
```

## Summary

| # | Option | How it works | Good at | Weak at | Fits when |
|---|---|---|---|---|---|
| A | Inside the API | FastAPI `BackgroundTasks` or a startup hook runs index and generate in the API process | One process, nothing extra to deploy | A restart loses work in progress without any error; slow LLM calls take up API workers; serving and generation can't scale separately | A demo where losing a run doesn't matter |
| B1 | Commands | `brief index` and `brief generate --all` run as commands (in their own RAG image, [ADR 0006](../docs/adr/0006-pipeline-is-its-own-project.md)) and write to the DB; the API only reads | Simplest separation; easy to test; each run is visible and can be repeated; no extra infrastructure | Nothing reacts to a click in the UI | Briefings are produced in batches and the UI never triggers a generation |
| B2 | Worker service, DB as the queue | A second Compose service from the same code picks up `pending` briefing rows and generates them | UI-triggered Regenerate works; runs survive restarts; no new infrastructure | Needs statuses, retries and handling of duplicate requests; the UI has to poll; checking the DB in a loop is crude at high volume | A user can request a generation and volume is low |
| B3 | Worker with a task queue | Celery, RQ or Arq with Redis; the API enqueues tasks and workers take them | Built-in retries, scheduling and concurrency limits; scales to many workers | Adds Redis and a queue library; task state lives in two places | Many users, frequent regenerations, or several job types |
| C | Pipeline microservice | A separate service with its own HTTP API; the app calls it | The pipeline can be deployed, scaled and versioned on its own; other apps can use it | Needs service-to-service auth, a contract, retries, two deployments and network failures to handle | Several products use the pipeline, or a separate team owns it |
| D | Workflow orchestrator | Prefect, Dagster or Airflow runs indexing (and possibly generation) as defined workflows | Step-by-step visibility, retries, scheduling, a record of what produced each output | Heavy to run and to learn; too much for one sources file | Many sources, scheduled scraping (Req 10), pipelines with many steps |
| E | Managed or serverless jobs | Cloud Run Jobs, AWS Batch or Lambda, triggered on a schedule or by an event | No servers to run; pay per use; scales to zero | Tied to one cloud provider; cold starts; harder to run and test locally | The app is deployed to a cloud and generation should run on its own schedule |
| F | Precompute at build time | Index and generate run once, and the outputs ship as seed data | Instant start, zero cost at runtime | Briefings are fixed; profile edits change nothing; mixes data with code | Only a static demo for the two fixed users |

## A. Inside the API

```mermaid
flowchart LR
    UI["React UI"] -->|HTTP| API
    subgraph API_PROC["API process"]
        API["FastAPI routes"]
        BG["BackgroundTasks<br/>index + generate"]
        API -.->|schedules| BG
    end
    API -->|read/write| DB[("POSTGRES relational")]
    BG -->|write briefings| DB
    BG <-->|embed / search| IDX[("Index · VECTOR STORE")]
    BG -->|LLM + embeddings| OAI["OpenAI"]

    class UI ui
    class API api
    class BG pipe
    class DB store
    class IDX vector
    class OAI ext
    classDef ui fill:#dbeafe,stroke:#1d4ed8,color:#0b1b3f
    classDef api fill:#dcfce7,stroke:#15803d,color:#052e16
    classDef pipe fill:#ede9fe,stroke:#6d28d9,color:#2e1065
    classDef store fill:#fef3c7,stroke:#b45309,color:#3b2005
    classDef vector fill:#ccfbf1,stroke:#0f766e,stroke-width:3px,color:#042f2e
    classDef file fill:#f5f5f4,stroke:#78716c,color:#1c1917
    classDef ext fill:#e5e7eb,stroke:#4b5563,color:#111827
```

## B1. Commands

```mermaid
flowchart LR
    UI["React UI"] -->|HTTP| API["FastAPI<br/>(read-only on briefings)"]
    API -->|read| DB[("POSTGRES relational")]

    OP(["Operator / make demo / cron"]) -.->|runs| CLI
    subgraph CLI_RUN["one-off container (RAG image)"]
        CLI["brief index<br/>brief generate --all"]
        PIPE["rag package"]
        CLI --> PIPE
    end
    CLI -->|write briefings| DB
    PIPE <-->|embed / search| IDX[("Index · VECTOR STORE")]
    PIPE -->|LLM + embeddings| OAI["OpenAI"]

    class UI ui
    class API api
    class CLI,PIPE pipe
    class DB store
    class IDX vector
    class OP trigger
    class OAI ext
    classDef ui fill:#dbeafe,stroke:#1d4ed8,color:#0b1b3f
    classDef api fill:#dcfce7,stroke:#15803d,color:#052e16
    classDef pipe fill:#ede9fe,stroke:#6d28d9,color:#2e1065
    classDef store fill:#fef3c7,stroke:#b45309,color:#3b2005
    classDef vector fill:#ccfbf1,stroke:#0f766e,stroke-width:3px,color:#042f2e
    classDef file fill:#f5f5f4,stroke:#78716c,color:#1c1917
    classDef trigger fill:#fce7f3,stroke:#be185d,color:#500724
    classDef ext fill:#e5e7eb,stroke:#4b5563,color:#111827
```

## B2. Worker service, DB as the queue

```mermaid
flowchart LR
    UI["React UI"] -->|"HTTP (poll status)"| API["FastAPI"]
    API -->|"insert pending briefing<br/>read results"| DB[("POSTGRES relational<br/>briefings.status")]

    subgraph WORKER["worker service (same image)"]
        LOOP["poll loop"]
        PIPE["rag package"]
        LOOP --> PIPE
    end
    LOOP <-->|"claim pending →<br/>write done / failed"| DB
    PIPE <-->|embed / search| IDX[("Index · VECTOR STORE")]
    PIPE -->|LLM + embeddings| OAI["OpenAI"]

    OP(["Operator / make demo"]) -.->|brief index| PIPE

    class UI ui
    class API api
    class LOOP,PIPE pipe
    class DB store
    class IDX vector
    class OP trigger
    class OAI ext
    classDef ui fill:#dbeafe,stroke:#1d4ed8,color:#0b1b3f
    classDef api fill:#dcfce7,stroke:#15803d,color:#052e16
    classDef pipe fill:#ede9fe,stroke:#6d28d9,color:#2e1065
    classDef store fill:#fef3c7,stroke:#b45309,color:#3b2005
    classDef vector fill:#ccfbf1,stroke:#0f766e,stroke-width:3px,color:#042f2e
    classDef file fill:#f5f5f4,stroke:#78716c,color:#1c1917
    classDef trigger fill:#fce7f3,stroke:#be185d,color:#500724
    classDef ext fill:#e5e7eb,stroke:#4b5563,color:#111827
```

## B3. Worker with a task queue

```mermaid
flowchart LR
    UI["React UI"] -->|HTTP| API["FastAPI"]
    API -->|enqueue task| Q[["Redis queue"]]
    API -->|read results| DB[("POSTGRES relational")]

    Q -->|deliver task| W1["Worker 1"]
    Q -->|deliver task| W2["Worker N"]
    W1 & W2 -->|write briefings| DB
    W1 & W2 <-->|embed / search| IDX[("Index · VECTOR STORE")]
    W1 & W2 -->|LLM + embeddings| OAI["OpenAI"]

    BEAT(["Scheduler<br/>(e.g. Celery beat)"]) -.->|"daily: generate all"| Q

    class UI ui
    class API api
    class W1,W2 pipe
    class DB store
    class IDX vector
    class Q queue
    class BEAT trigger
    class OAI ext
    classDef ui fill:#dbeafe,stroke:#1d4ed8,color:#0b1b3f
    classDef api fill:#dcfce7,stroke:#15803d,color:#052e16
    classDef pipe fill:#ede9fe,stroke:#6d28d9,color:#2e1065
    classDef store fill:#fef3c7,stroke:#b45309,color:#3b2005
    classDef vector fill:#ccfbf1,stroke:#0f766e,stroke-width:3px,color:#042f2e
    classDef file fill:#f5f5f4,stroke:#78716c,color:#1c1917
    classDef queue fill:#ffedd5,stroke:#c2410c,color:#431407
    classDef trigger fill:#fce7f3,stroke:#be185d,color:#500724
    classDef ext fill:#e5e7eb,stroke:#4b5563,color:#111827
```

## C. Pipeline microservice

```mermaid
flowchart LR
    UI["React UI"] -->|HTTP| API["App API<br/>(FastAPI)"]
    API -->|read/write| DB[("App DB · POSTGRES relational")]

    API -->|"HTTP + service auth<br/>POST /briefings"| PAPI
    subgraph PIPE_SVC["Pipeline service (own deploy)"]
        PAPI["Pipeline API"]
        PIPE["rag package"]
        PAPI --> PIPE
    end
    PIPE <-->|embed / search| IDX[("Index · VECTOR STORE")]
    PIPE -->|LLM + embeddings| OAI["OpenAI"]
    PAPI -.->|"callback / result"| API

    OTHER["Other consumers"] -.->|HTTP| PAPI

    class UI ui
    class API api
    class PAPI,PIPE pipe
    class DB store
    class IDX vector
    class OAI,OTHER ext
    classDef ui fill:#dbeafe,stroke:#1d4ed8,color:#0b1b3f
    classDef api fill:#dcfce7,stroke:#15803d,color:#052e16
    classDef pipe fill:#ede9fe,stroke:#6d28d9,color:#2e1065
    classDef store fill:#fef3c7,stroke:#b45309,color:#3b2005
    classDef vector fill:#ccfbf1,stroke:#0f766e,stroke-width:3px,color:#042f2e
    classDef file fill:#f5f5f4,stroke:#78716c,color:#1c1917
    classDef ext fill:#e5e7eb,stroke:#4b5563,color:#111827
```

## D. Workflow orchestrator

```mermaid
flowchart LR
    UI["React UI"] -->|HTTP| API["FastAPI"]
    API -->|read| DB[("POSTGRES relational")]

    subgraph ORCH["Orchestrator (Prefect / Dagster / Airflow)"]
        direction TB
        S["scrape (Req 10)"] --> C["clean + date"] --> E["embed → index"]
        E --> G["generate per user"]
    end
    SCHED(["Schedule / sensor<br/>on new sources"]) -.->|triggers| S
    E <--> IDX[("Index · VECTOR STORE")]
    G -->|write briefings| DB
    C & E & G -->|LLM + embeddings| OAI["OpenAI"]
    ORCH -.->|"run history,<br/>retries, lineage"| UIO["Orchestrator UI"]

    class UI ui
    class API api
    class S,C,E,G pipe
    class DB store
    class IDX vector
    class SCHED trigger
    class OAI,UIO ext
    classDef ui fill:#dbeafe,stroke:#1d4ed8,color:#0b1b3f
    classDef api fill:#dcfce7,stroke:#15803d,color:#052e16
    classDef pipe fill:#ede9fe,stroke:#6d28d9,color:#2e1065
    classDef store fill:#fef3c7,stroke:#b45309,color:#3b2005
    classDef vector fill:#ccfbf1,stroke:#0f766e,stroke-width:3px,color:#042f2e
    classDef file fill:#f5f5f4,stroke:#78716c,color:#1c1917
    classDef trigger fill:#fce7f3,stroke:#be185d,color:#500724
    classDef ext fill:#e5e7eb,stroke:#4b5563,color:#111827
```

## E. Managed or serverless jobs

```mermaid
flowchart LR
    UI["React UI"] -->|HTTP| API["FastAPI<br/>(container service)"]
    API -->|read| DB[("Managed POSTGRES relational")]

    SCHED(["Cloud scheduler<br/>e.g. daily 06:00"]) -.->|trigger| JOB
    EVT(["Event: new sources file<br/>in object storage"]) -.->|trigger| IJOB
    subgraph CLOUD["Managed job runner (Cloud Run Jobs / AWS Batch)"]
        IJOB["brief index"]
        JOB["brief generate --all"]
    end
    IJOB -->|write| IDX[("Index · VECTOR STORE<br/>object storage / managed")]
    JOB <-->|search| IDX
    JOB -->|write briefings| DB
    IJOB & JOB -->|LLM + embeddings| OAI["OpenAI"]

    class UI ui
    class API api
    class IJOB,JOB pipe
    class DB store
    class IDX vector
    class SCHED,EVT trigger
    class OAI ext
    classDef ui fill:#dbeafe,stroke:#1d4ed8,color:#0b1b3f
    classDef api fill:#dcfce7,stroke:#15803d,color:#052e16
    classDef pipe fill:#ede9fe,stroke:#6d28d9,color:#2e1065
    classDef store fill:#fef3c7,stroke:#b45309,color:#3b2005
    classDef vector fill:#ccfbf1,stroke:#0f766e,stroke-width:3px,color:#042f2e
    classDef file fill:#f5f5f4,stroke:#78716c,color:#1c1917
    classDef trigger fill:#fce7f3,stroke:#be185d,color:#500724
    classDef ext fill:#e5e7eb,stroke:#4b5563,color:#111827
```

## F. Precompute at build time

```mermaid
flowchart LR
    subgraph BUILD["Build time (CI or dev machine)"]
        SRC[/"sources_06-05-25.json"/] --> IDXB["brief index"]
        IDXB --> GEN["brief generate --all"]
        GEN --> SEED[/"seed data<br/>(briefings JSON / SQL)"/]
        GEN -->|LLM + embeddings| OAI["OpenAI"]
    end
    SEED -->|"baked into image /<br/>loaded at prestart"| DB[("POSTGRES relational")]

    UI["React UI"] -->|HTTP| API["FastAPI<br/>(read-only)"]
    API -->|read| DB

    class UI ui
    class API api
    class IDXB,GEN pipe
    class DB store
    class SRC,SEED file
    class OAI ext
    classDef ui fill:#dbeafe,stroke:#1d4ed8,color:#0b1b3f
    classDef api fill:#dcfce7,stroke:#15803d,color:#052e16
    classDef pipe fill:#ede9fe,stroke:#6d28d9,color:#2e1065
    classDef store fill:#fef3c7,stroke:#b45309,color:#3b2005
    classDef vector fill:#ccfbf1,stroke:#0f766e,stroke-width:3px,color:#042f2e
    classDef file fill:#f5f5f4,stroke:#78716c,color:#1c1917
    classDef ext fill:#e5e7eb,stroke:#4b5563,color:#111827
```

## How the options lead into each other

As long as the pipeline is a package that never imports FastAPI and is called through one `generate(profile, index)` function, most options add to the previous one rather than replacing it. A and F are dead ends: A ties the pipeline to the API process, and F removes the ability to regenerate. Green is the chosen starting point, purple the later steps and dashed grey the dead ends.

```mermaid
flowchart LR
    B1["B1 Commands"] -->|"+ Regenerate button"| B2["B2 Worker, DB as queue"]
    B2 -->|"+ volume, retries"| B3["B3 Worker with queue"]
    B3 -->|"+ other consumers"| C["C Microservice"]
    B1 -->|"+ cloud schedule"| E["E Managed jobs"]
    E --> C
    B1 -.->|"+ scraper (Req 10)"| D["D Orchestrator"]
    A["A Inside the API"]
    F["F Precompute"]

    class B1 chosen
    class B2,B3,C,D,E later
    class A,F dead
    classDef chosen fill:#dcfce7,stroke:#15803d,stroke-width:3px,color:#052e16
    classDef later fill:#ede9fe,stroke:#6d28d9,color:#2e1065
    classDef dead fill:#f3f4f6,stroke:#9ca3af,stroke-dasharray:5 5,color:#6b7280
```
