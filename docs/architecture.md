# Architecture at a glance

A one-page summary of what's decided and what's still open. The reasoning is in [decisions/](../decisions/): [requirements.md](../decisions/requirements.md), [step-by-step-approach.md](../decisions/step-by-step-approach.md), [index-pipeline.md](../decisions/index-pipeline.md) and [generate-pipeline.md](../decisions/generate-pipeline.md).

In every diagram, a dashed node or arrow means something that is **later or not yet decided**. Colours follow [process-layout-options.md](../decisions/process-layout-options.md). Storage comes in three types, and each has its own colour, shape and label:

```mermaid
flowchart LR
    V[("Vector store<br/>embeddings + similarity search")]
    R[("Relational DB · Postgres<br/>rows, joins, transactions")]
    F[/"File / cache<br/>JSON, per-interest cache"/]
    class V vector
    class R store
    class F file
    classDef vector fill:#ccfbf1,stroke:#0f766e,stroke-width:3px,color:#042f2e
    classDef store fill:#fef3c7,stroke:#b45309,color:#3b2005
    classDef file fill:#f5f5f4,stroke:#78716c,color:#1c1917
```

The Index has two stores ([ADR 0001](adr/0001-postgres-records-qdrant-vectors.md)): source records in their own Postgres server, separate from the App DB, and vectors in Qdrant. Both sit behind interfaces (`SourceRecordStore`, `VectorStore`) with shared contract tests, so either can be swapped. Postgres also keeps the failed sources that wait to be tried again, in the `failed_source` table behind `FailedSourceStore`.

## 1. Full system (B1: the RAG pipeline runs as commands)

```mermaid
flowchart LR
    SRC[/"Sources · JSON file<br/>scraper stream later"/]
    OP(["make demo / operator<br/>scheduler later"])

    subgraph CLI["brief CLI (RAG image)"]
        IDXC["brief index"]
        GENC["brief generate --all"]
        subgraph PKG["rag package · no FastAPI · no app DB"]
            IP["Index pipeline"]
            GP["Generate pipeline"]
        end
        IDXC --> IP
        GENC --> GP
    end

    STORE[("Index vectors · VECTOR STORE<br/>Chunk + source embeddings<br/>Qdrant")]
    IDB[("Index DB · POSTGRES relational<br/>Source records · statuses · checks")]
    DB[("App DB · POSTGRES relational<br/>User · Profile · Briefing · briefing_citation")]
    OAI["OpenAI<br/>gpt-5.6-luna · embeddings"]

    API["FastAPI<br/>read-only on briefings"]
    UI["Frontend"]
    DASH["Eval dashboard"]
    SKILL["Testing skill"]

    OP -.->|runs| IDXC & GENC
    SRC --> IP --> STORE
    IP --> IDB
    STORE & IDB --> GP
    DB -->|profiles + history| GENC
    GENC -->|briefing + citations| DB
    IP & GP <--> OAI
    UI --> API --> DB
    DASH --> API
    SKILL -.->|checks| API

    class UI,DASH ui
    class API api
    class IDXC,GENC,IP,GP pipe
    class DB,IDB store
    class STORE vector
    class SRC file
    class OP trigger
    class OAI,SKILL ext
    classDef ui fill:#dbeafe,stroke:#1d4ed8,color:#0b1b3f
    classDef api fill:#dcfce7,stroke:#15803d,color:#052e16
    classDef pipe fill:#ede9fe,stroke:#6d28d9,color:#2e1065
    classDef store fill:#fef3c7,stroke:#b45309,color:#3b2005
    classDef vector fill:#ccfbf1,stroke:#0f766e,stroke-width:3px,color:#042f2e
    classDef file fill:#f5f5f4,stroke:#78716c,color:#1c1917
    classDef trigger fill:#fce7f3,stroke:#be185d,color:#500724
    classDef ext fill:#e5e7eb,stroke:#4b5563,color:#111827
```

| Service | What it does and owns |
|---|---|
| **Sources** | Raw scraped web pages: the sample JSON now, a stream from the Collect pipeline (scraper) later. They are only read, and only through a `SourceLoader`. |
| **Trigger** (operator, `make demo`, scheduler later) | Decides *when* indexing and generation run. It holds no logic of its own. |
| **brief CLI** | The only bridge between the RAG pipeline and the app's database. It loads profiles and history, calls the RAG pipeline, and saves briefings, citations and run records. It lives in the `rag/` project with the `rag` package, and shares no code with the app ([ADR 0006](adr/0006-pipeline-is-its-own-project.md)). |
| **Index pipeline** | Runs once a day. Checks each raw source, then turns it into clean, dated, enriched, chunked and embedded records, once per source. It is incremental, gives the same result when re-run, and one bad source never stops a run. |
| **Generate pipeline** | Takes a profile, a date window and an exclusion set, and returns one checked, cited Markdown briefing. It never touches the database. |
| **Index DB** (Postgres) | The source of truth for Source records, statuses and check results, partitioned by published week. It also keeps a record of each Index run. Only the last month of sources is kept. |
| **Index vectors** (Qdrant) | Chunk and source embeddings with the fields searches filter on. Answers "similar chunks inside a date window, in these regions" at about 700 searches a second at peak. |
| **App DB** | The app's record of users, profiles, briefings, `briefing_citation` rows (which are the Briefing history) and runs. |
| **OpenAI** | An external service: embeddings at index time and for queries, plus `gpt-5.6-luna` for enrichment, reranking and writing. Rate limits and cost are its constraints. |
| **FastAPI** | Serves stored briefings and profile edits in milliseconds, scoped to the current user. It never starts a pipeline run. |
| **Frontend** | A thin client for reading briefings and editing your own profile. It holds no business logic. |
| **Eval dashboard** | Shows run metrics (freshness, relevance, grounding, cost, time) over time, so pipeline settings can be compared. It only reads. |
| **Testing skill** | Lets a coding agent start the app and run the same checks as G8 against the API's output. |

## 2. RAG pipeline

```mermaid
flowchart LR
    subgraph IDX["Index · once per source"]
        L["Load + checks<br/>SourceLoader"] --> C["Clean + checks"] --> D["Date by rules<br/>loader · URL · text"] --> EN["Enrich<br/>Batch API · summary · regions · topics<br/>date + quote if rules found none"] --> CH["Chunk"] --> EM["Embed"] --> DUP["Group near-duplicates<br/>cluster_id"] --> S[("Index · VECTOR STORE<br/>Qdrant")]
    end

    subgraph SH["Generate · per user, one query per interest"]
        Q["Query per interest"] --> R["Search inside window"] --> RR["Rerank<br/>reopened (Gen #11)"] --> CA[/"Per-interest cache<br/>reopened (Gen #8)"/]
    end

    subgraph PU["Generate · once per user"]
        M["Merge<br/>RRF · dedupe · min per interest<br/>drop excluded"] --> W["Write<br/>gpt-5.6-luna → JSON"] --> RE["Render Markdown<br/>+ Sources list"] --> K["Check<br/>fresh · cited · length"] --> B["Briefing"]
    end

    P(["Profile + window_start + as_of"]) --> Q
    S --> R
    CA --> M
    H[("Briefing history · POSTGRES relational<br/>briefing_citation rows")] -.->|exclude| M

    class L,C,D,CH,EM,DUP,Q,R,M,W,RE,K pipe
    class EN,RR pipe
    class H store
    class S vector
    class CA file
    class P trigger
    class B api
    classDef pipe fill:#ede9fe,stroke:#6d28d9,color:#2e1065
    classDef store fill:#fef3c7,stroke:#b45309,color:#3b2005
    classDef vector fill:#ccfbf1,stroke:#0f766e,stroke-width:3px,color:#042f2e
    classDef file fill:#f5f5f4,stroke:#78716c,color:#1c1917
    classDef trigger fill:#fce7f3,stroke:#be185d,color:#500724
    classDef api fill:#dcfce7,stroke:#15803d,color:#052e16
    style RR stroke-dasharray: 5 5
    style CA stroke-dasharray: 5 5
    style H stroke-dasharray: 5 5
```

Every box sits behind an interface and has an offline fake for tests. The Index stages are settled ([index-pipeline.md](../decisions/index-pipeline.md)). Retrieval runs per user; whether reranking and a cache are still shared per interest is reopened for the Generate session. The Briefing history comes with the later cadence epic.

## 3. Backend (FastAPI)

Conventions, testing and the status of each backend concern are in [backend.md](backend.md). The data model is in [data-model.md](data-model.md), and the per-user API in [ADR 0004](adr/0004-per-user-api-under-me.md).

The routes live under `/me`, so a user can only ever reach their own data. Access control is one `current_user` dependency: for now a stub that reads an `X-User-Id` header, with real auth later. All routes are served under the `/api/v1` prefix. The `/me` routes read and write through the `UserStore` and `BriefingStore` interfaces, so the file stores can give way to Postgres (the App DB) without changing a route ([ADR 0005](adr/0005-storage-behind-interfaces.md)).

```mermaid
flowchart LR
    UI["Frontend"] --> AUTH["current_user<br/>dependency"]
    subgraph API["FastAPI"]
        AUTH --> ME["GET /me<br/>PUT /me/profile"]
        AUTH --> BR["GET /me/briefings<br/>GET /me/briefings/latest<br/>GET /me/briefings/:id"]
        AUTH -.-> LATER["later: PUT /me/cadence<br/>POST /me/briefings/regenerate"]
        HEALTH["GET /health"]
        RUNS["later: GET /runs"]
    end
    ME & BR --> DB[("App DB · POSTGRES relational")]
    RUNS -.-> DB
    DASH["Eval dashboard"] -.-> RUNS

    class UI,DASH ui
    class AUTH,ME,BR,HEALTH,RUNS,LATER api
    class DB store
    classDef ui fill:#dbeafe,stroke:#1d4ed8,color:#0b1b3f
    classDef api fill:#dcfce7,stroke:#15803d,color:#052e16
    classDef store fill:#fef3c7,stroke:#b45309,color:#3b2005
    style LATER stroke-dasharray: 5 5
    style RUNS stroke-dasharray: 5 5
```

| Endpoint | What it does |
|---|---|
| `GET /health` | Liveness check, used by the testing skill |
| `GET /login/users` | Stub login only: the ids and names you can sign in as. Removed with real auth |
| `GET /me` | The current user and their profile |
| `PUT /me/profile` | Edit position, interests and location. Applies from the next briefing |
| `GET /me/briefings` | List past briefings: date and headline. Not paged |
| `GET /me/briefings/latest` | Today's briefing, as Markdown. *Later* also its citations and profile snapshot |
| `GET /me/briefings/:id` | One past briefing. Treat the id as an opaque string |
| *later* `GET /runs` | Index and generate runs with scores, cost and time, for the dashboard |
| *later* `PUT /me/cadence` | Daily, weekdays or weekly, plus a timezone |
| *later* `POST /me/briefings/regenerate` | Queue a new briefing that replaces today's (at most one a day). Needs B2 or B3 |

## 4. Frontend

Kept minimal, since the frontend isn't judged.

```mermaid
flowchart LR
    U(["User"]) --> PICK["Choose user<br/>(stub login)"]
    PICK --> TODAY["Today's briefing"]
    TODAY --> SRCL["Open a cited source"]
    TODAY --> HIST["Past briefings"] --> ONE["Read a past briefing"]
    TODAY --> PROF["View / edit profile"]
    PROF -.-> CAD["later: set cadence"]
    TODAY -.-> REGEN["later: regenerate"]

    class PICK,TODAY,SRCL,HIST,ONE,PROF,CAD,REGEN ui
    class U trigger
    classDef ui fill:#dbeafe,stroke:#1d4ed8,color:#0b1b3f
    classDef trigger fill:#fce7f3,stroke:#be185d,color:#500724
    style CAD stroke-dasharray: 5 5
    style REGEN stroke-dasharray: 5 5
```

User actions: choose a user, read today's briefing, open a cited source, browse and read past briefings, view and edit the profile. Later: set cadence, regenerate.

It uses React, Vite and TypeScript. The profile has its own page (`#/profile`). There is no router: a refresh signs you out, and past briefings have no URL of their own.

- **Briefing Markdown is rendered without raw HTML**, because it quotes scraped web pages.
- **Seed briefings are labelled as placeholders** and cite `example.com`, so nothing invented can be mistaken for real output.
- **Look:** the briefing sits in its own framed card, with square corners throughout and the signed-in name next to the title. It is black and white, with red only for highlights (links, the open briefing, focus, the primary action), and passes WCAG AA contrast in light and dark mode.

## 5. Deployment (example)

> **This section is an example, not a decision.** It shows one way to host the architecture above, using AWS because the storage research already uses AWS prices ([briefing-storage-options.md](../decisions/briefing-storage-options.md)). No cloud has been chosen, and nothing is deployed yet. Every service named here could be swapped for its equivalent elsewhere (see the table below).

The plan is to run everything locally in Docker Compose. So far [compose.yml](../compose.yml) runs the index's Postgres and Qdrant. There are no Dockerfiles or `make demo` yet. In the example, each Compose service maps to one managed service, and the same two images (the app and the RAG pipeline) run in both places.

![Example deployment on AWS, with vendor logos](diagrams/deployment-example.png)

The diagram is drawn as code in [diagrams/deployment_example.py](diagrams/deployment_example.py) with the [`diagrams`](https://diagrams.mingrammer.com/) library, which ships the AWS, Postgres, Qdrant, FastAPI and GitHub Actions icons. The OpenAI logo comes from [Simple Icons](https://simpleicons.org/) (CC0). To redraw it after a change, run `uv run --with diagrams python docs/diagrams/deployment_example.py` from the repo root (needs Graphviz).

| Part | Locally (Compose) | Example on AWS | Equivalent elsewhere | Why this shape |
|---|---|---|---|---|
| Frontend | Vite dev server | S3 + CloudFront | Vercel, Netlify, Cloud Storage + Cloud CDN | Static files, so a CDN serves them and FastAPI doesn't have to |
| API | `uvicorn` container | ECS Fargate service behind a load balancer | Cloud Run service, Fly.io | One stateless image, scaled by request load |
| `brief index`, `brief generate --all` | `make demo` | ECS tasks started daily by EventBridge Scheduler | Cloud Run Jobs + Cloud Scheduler | B1 unchanged: the same commands, run on a timer instead of by hand |
| App DB | `postgres:18` container | RDS for PostgreSQL | Cloud SQL, Neon | Managed backups, and read replicas if serving needs them |
| Index DB | a second `postgres:18` container | A second RDS instance | Cloud SQL, Neon | Kept apart from the App DB ([ADR 0001](adr/0001-postgres-records-qdrant-vectors.md)) |
| Index vectors | `qdrant` container | Qdrant Cloud, in the same AWS region | Qdrant Cloud on GCP, or self-hosted Qdrant on ECS | Managed, and sized for about 700 searches a second at peak |
| Secrets | git-ignored `.env` | Secrets Manager | Secret Manager, Vercel env | Secrets never live in an image or the repo |
| Images | built locally | ECR, pushed by GitHub Actions | Artifact Registry, GHCR | One image per project ([ADR 0006](adr/0006-pipeline-is-its-own-project.md)) |
| Logs and metrics | the terminal | CloudWatch | Cloud Logging | Pipeline metrics still go to Run records for the dashboard |

**How it grows, still as an example.** Each step adds a service and changes no existing code:

- **Regenerate from the UI (B2 or B3).** The API records a request, and a worker service built from the RAG image does the generating. SQS is the example queue. The API still never runs the RAG pipeline itself.
- **Generation for many users.** `brief generate --all` fans out to many ECS tasks or AWS Batch jobs with a concurrency limit, or uses OpenAI's Batch API overnight ([process-layout-options.md](../decisions/process-layout-options.md)).
- **Continuous indexing.** Once the Collect pipeline exists, a worker fed by a queue of new sources replaces the daily index task.

## Decided

- **Process layout B1.** `brief index` and `brief generate --all` are commands, and the API only reads. Workers or managed jobs (B3/E) come later and are loops around the same functions.
- **RAG pipeline independence.** The app (`backend/`) and the RAG pipeline (`rag/`) are separate projects, each with its own venv and image, and share no code. They meet only in the App DB, whose schema `backend` owns. The `brief` CLI does the App DB reads and writes ([ADR 0006](adr/0006-pipeline-is-its-own-project.md)).
- **Swappable components.** Every component sits behind an interface with an offline fake, and every module is tested.
- **LangChain inside the interfaces.** It implements the chunker, the embedder and the LLM calls, and its types never cross an interface. LangSmith tracing is off, and LLM calls use `store=False` ([ADR 0007](adr/0007-langchain-inside-interfaces.md)).
- **Models.** `gpt-5.6-luna` for writing, and an OpenAI embedding model.
- **Generated ahead of time.** Briefings are generated ahead of time and users never wait for one. Nothing in the first UI starts a generation.
- **Per-source work happens once.** Checking, cleaning, dating, enrichment, embedding and grouping happen in Index, once per source. Retrieval runs per user, one query per interest, and the store is sized for it (1M users, about 5M searches a day).
- **Index.** Runs once a day with the Batch API. Postgres for records and Qdrant for vectors, each behind an interface. Only the last month is kept. Every source passes a checks package and ends with one status. Details in [index-pipeline.md](../decisions/index-pipeline.md) and [docs/adr/](adr/).
- **The briefing.** Fresh (G1), cited (G4), grounded (G5), one page of Markdown (G6), with a profile snapshot (G7), and one check before saving (G8).
- **Dates.** Dates come from rules first, the LLM last. Every Source gets a date method or is marked undated, a date is never guessed, and undated sources are left out of briefings.
- **One clock.** Every run takes an `as_of` date. In production it is the real date in UTC, because the service is global. The demo moves the clock back to 6 May 2025.
- **No-repeat hooks.** `window_start` and `exclude` are inputs, and citations are saved as rows (G13).
- **Per-user API.** Every route is scoped to the current user, so access control lives in one place.

## Open questions

Numbers refer to the "Still to define" lists in [index-pipeline.md](../decisions/index-pipeline.md) (Index #n) and [generate-pipeline.md](../decisions/generate-pipeline.md) (Gen #n).

**Scope**
- Is the sources file the whole input, or a sample of a stream? (asked to the team)
- Briefing deadline and time zones (Gen #1–2). The Index target is set: 1M users, 100k sources a day, one month kept.
- How often users expect a briefing (Gen #22)

**Index**
- None. All settled in [index-pipeline.md](../decisions/index-pipeline.md). Later work is under Additional features in [requirements.md](../decisions/requirements.md).

**Generate**
- Schedule, cut-off and time zones, parallel calls or the Batch API (Gen #2–3)
- `as_of` for the demo, whether position counts as an interest, normalising interests (Gen #4–6)
- Queries, merging, location boost, keyword search (Gen #7–12). The per-interest cache (Gen #8) and shared reranking (Gen #11) are reopened by the move to per-user retrieval
- Length, personal or shared sections, layout, JSON output, what the writer sees, the prompt (Gen #13–18)
- A failed check, too few sources (Gen #19–20)
- How relevance and grounding are scored (Gen #21)
- Cadence: the window rule, repeated stories, cache depth, how far history looks back (Gen #22–27)

**Backend and frontend**
- The final route list, and when stub login becomes real auth
- When the file stores give way to the App DB, and what a briefing id is once there can be more than one a day
- Which cloud to deploy on. [Section 5](#5-deployment-example) is an example on AWS, not a choice
- How the built frontend is served (from FastAPI or a CDN), once deployment is in scope. The example uses a CDN
- Whether the dashboard lives in the frontend or is its own app
