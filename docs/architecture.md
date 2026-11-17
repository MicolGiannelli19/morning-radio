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

The Index is proposed as pgvector inside Postgres (Index #2), so it may physically be the same server as the App DB. It is drawn as a vector store because similarity search is its job, and it sits behind a `SourceStore` interface so it can move to a dedicated vector database.

## 1. Full system (B1: the pipeline runs as commands)

```mermaid
flowchart LR
    SRC[/"Sources · JSON file<br/>scraper stream later"/]
    OP(["make demo / operator<br/>scheduler later"])

    subgraph CLI["brief CLI (backend image)"]
        IDXC["brief index"]
        GENC["brief generate --all"]
        subgraph PKG["pipeline package · no FastAPI · no app DB"]
            IP["Index pipeline"]
            GP["Generate pipeline"]
        end
        IDXC --> IP
        GENC --> GP
    end

    STORE[("Index · VECTOR STORE<br/>Source · Chunk + embeddings · Run<br/>pgvector proposed")]
    DB[("App DB · POSTGRES relational<br/>User · Profile · Briefing · briefing_citation")]
    OAI["OpenAI<br/>gpt-5.6-luna · embeddings"]

    API["FastAPI<br/>read-only on briefings"]
    UI["Frontend"]
    DASH["Eval dashboard"]
    SKILL["Testing skill"]

    OP -.->|runs| IDXC & GENC
    SRC --> IP --> STORE
    STORE --> GP
    DB -->|profiles + history| GENC
    GENC -->|briefing + citations| DB
    IP & GP <--> OAI
    UI --> API --> DB
    DASH --> API
    SKILL -.->|checks| API

    class UI,DASH ui
    class API api
    class IDXC,GENC,IP,GP pipe
    class DB store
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
| **brief CLI** | The only bridge between the pipeline and the app's database. It loads profiles and history, calls the pipeline, and saves briefings, citations and run records. |
| **Index pipeline** | Turns each raw source into clean, dated, enriched, chunked and embedded records, once per source. It is incremental, gives the same result when re-run, and one bad source never stops a run. |
| **Generate pipeline** | Takes a profile, a date window and an exclusion set, and returns one checked, cited Markdown briefing. It never touches the database. |
| **Index (store)** | Holds Sources, Chunks and their embeddings. It answers "similar chunks inside a date window" quickly at any history size. |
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
        L["Load<br/>SourceLoader"] --> C["Clean"] --> D["Date<br/>URL, then LLM + quote"] --> EN["Enrich<br/>summary · region · topics"] --> CH["Chunk"] --> EM["Embed"] --> DUP["Group near-duplicates<br/>cluster_id"] --> S[("Index · VECTOR STORE<br/>Source + Chunk embeddings")]
    end

    subgraph SH["Generate · once per interest per day"]
        Q["Query per interest"] --> R["Search inside window"] --> RR["Rerank"] --> CA[/"Per-interest cache<br/>backend open (Gen #8)"/]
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
    style EN stroke-dasharray: 5 5
    style RR stroke-dasharray: 5 5
    style H stroke-dasharray: 5 5
```

Every box sits behind an interface and has an offline fake for tests. Enrich and Rerank are proposals, and the Briefing history comes with the later cadence epic.

## 3. Backend (FastAPI)

The routes are a proposal. They live under `/me`, so a user can only ever reach their own data. Access control is one `current_user` dependency, a stub now and real auth later.

```mermaid
flowchart LR
    UI["Frontend"] --> AUTH["current_user<br/>dependency"]
    subgraph API["FastAPI"]
        AUTH --> ME["GET /me<br/>PUT /me/profile"]
        AUTH --> BR["GET /me/briefings<br/>GET /me/briefings/latest<br/>GET /me/briefings/:id"]
        AUTH -.-> LATER["later: PUT /me/cadence<br/>POST /me/briefings/regenerate"]
        HEALTH["GET /health"]
        RUNS["GET /runs"]
    end
    ME & BR --> DB[("App DB · POSTGRES relational")]
    RUNS --> DB
    DASH["Eval dashboard"] --> RUNS

    class UI,DASH ui
    class AUTH,ME,BR,HEALTH,RUNS,LATER api
    class DB store
    classDef ui fill:#dbeafe,stroke:#1d4ed8,color:#0b1b3f
    classDef api fill:#dcfce7,stroke:#15803d,color:#052e16
    classDef store fill:#fef3c7,stroke:#b45309,color:#3b2005
    style LATER stroke-dasharray: 5 5
```

| Endpoint | What it does |
|---|---|
| `GET /health` | Liveness check, used by the testing skill and Compose |
| `GET /me` | The current user and their profile |
| `PUT /me/profile` | Edit position, interests and location. Applies from the next briefing |
| `GET /me/briefings` | List past briefings: date and headline |
| `GET /me/briefings/latest` | Today's briefing: Markdown, citations and profile snapshot |
| `GET /me/briefings/:id` | One past briefing |
| `GET /runs` | Index and generate runs with scores, cost and time, for the dashboard |
| *later* `PUT /me/cadence` | Daily, weekdays or weekly, plus a timezone (MIC-25) |
| *later* `POST /me/briefings/regenerate` | Queue a new briefing. Needs B2 or B3 |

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

## Decided

- **Process layout B1.** `brief index` and `brief generate --all` are commands, and the API only reads. Workers or managed jobs (B3/E) come later and are loops around the same functions.
- **Pipeline independence.** The pipeline package never imports FastAPI or the app's DB models. The CLI does the DB reads and writes.
- **Swappable components.** Every component sits behind an interface with an offline fake, and every module is tested.
- **Models.** `gpt-5.6-luna` for writing, and an OpenAI embedding model.
- **Generated ahead of time.** Briefings are generated ahead of time and users never wait for one. Nothing in the first UI starts a generation.
- **Shared work happens once.** Per-source work happens in Index. Per-interest retrieval happens once a day and is shared by every user with that interest. The per-user step is a merge plus one LLM call.
- **The briefing.** Fresh (G1), cited (G4), grounded (G5), one page of Markdown (G6), with a profile snapshot (G7), and one check before saving (G8).
- **Dates.** Every Source gets a dated method or is marked undated, and a date is never guessed.
- **No-repeat hooks.** `window_start` and `exclude` are inputs, and citations are saved as rows (G13).
- **Per-user API.** Every route is scoped to the current user, so access control lives in one place.

## Open questions

Numbers refer to the "Still to define" lists in [index-pipeline.md](../decisions/index-pipeline.md) (Index #n) and [generate-pipeline.md](../decisions/generate-pipeline.md) (Gen #n).

**Scope**
- Is the sources file the whole input, or a sample of a stream? (asked to the team)
- Target scale: number of users, sources a day, history kept (Index #1, Gen #1)
- How often users expect a briefing (Gen #22)

**Index**
- Store: pgvector in the app's Postgres or a separate database, who owns the schema, how long data is kept (Index #2–5)
- Source identity, and the near-duplicate threshold (Index #6–7)
- Cleaning rules, and chunk size (Index #8–9)
- Order of date methods, and undated sources (Index #10–11)
- What to extract in the LLM read, direct calls or the Batch API, region values (Index #12–14)
- Embedding model, and when to re-index (Index #15–16)

**Generate**
- Schedule, cut-off and time zones, parallel calls or the Batch API (Gen #2–3)
- `as_of` for the demo, whether position counts as an interest, normalising interests (Gen #4–6)
- Queries, cache key, merging, location boost, reranking, keyword search (Gen #7–12)
- Length, personal or shared sections, layout, JSON output, what the writer sees, the prompt (Gen #13–18)
- A failed check, too few sources (Gen #19–20)
- How relevance and grounding are scored (Gen #21)
- Cadence: the window rule, repeated stories, cache depth, how far history looks back (Gen #22–27)

**Backend and frontend**
- The final route list, and when stub login becomes real auth
- Whether the dashboard lives in the frontend or is its own app
