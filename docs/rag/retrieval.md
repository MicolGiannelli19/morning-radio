# Retrieval

How a user's profile becomes the short list of sources their briefing is written from. Retrieval is the first half of the **Generate pipeline**. It runs per user inside `brief generate`, reads only what [ingestion](ingestion.md) has stored, and hands its result to the writer. This page is the high-level walk-through. The requirements and every open question are in [generate-pipeline.md](../../decisions/generate-pipeline.md), and the options behind them in [rag-pipeline-options.md](../../decisions/rag-pipeline-options.md).

**This page describes the design, and parts of it are still proposals.** The overall shape and the guarantees below are settled. Most of the details inside each step are not, and each proposal is marked, with its number in the "Still to define" list of [generate-pipeline.md](../../decisions/generate-pipeline.md) (Gen #n).

**What is built** (`rag/rag/generate/retrieve.py`) is the simplest version, to run the service end to end: one search per interest, a minimum similarity, RRF, `exclude`, and at most 12 sources (one per interest if a profile has more than 12). Reranking, the location boost, keyword search, query caching and the log of candidates aren't. The numbers it uses are proposals.

## In one picture

```mermaid
flowchart LR
    P(["Profile<br/>+ as_of · window_start · exclude"])
    subgraph PER["Per interest"]
        Q["1 Build query<br/>+ embed"] --> S["2 Search<br/>inside the window"] --> RR["3 Rerank<br/>reopened (Gen #11)"]
    end
    subgraph USER["Once per user"]
        M["4 Merge<br/>RRF · dedupe · min per interest<br/>drop excluded"] --> H["5 Hand to writer<br/>fixed list of citable ids"]
    end
    P --> Q
    V[("Index vectors · VECTOR STORE<br/>Qdrant")] --> S
    R[("Index DB · POSTGRES relational<br/>summaries · titles · dates")] --> H
    RR --> M
    H --> W["Write the briefing"]

    class Q,S,RR,M,H pipe
    class P trigger
    class V vector
    class R store
    class W api
    classDef pipe fill:#ede9fe,stroke:#6d28d9,color:#2e1065
    classDef store fill:#fef3c7,stroke:#b45309,color:#3b2005
    classDef vector fill:#ccfbf1,stroke:#0f766e,stroke-width:3px,color:#042f2e
    classDef trigger fill:#fce7f3,stroke:#be185d,color:#500724
    classDef api fill:#dcfce7,stroke:#15803d,color:#052e16
    style RR stroke-dasharray: 5 5
```

## Inputs and output

**In:**

- A **Profile**: position, free-text interests (such as "telemedicine") and location.
- `as_of`: the date the briefing is for, from the same clock as ingestion.
- `window_start`: the oldest publish date allowed. The caller sets it, and it is never earlier than `as_of − 1 month`, which is the default.
- `exclude`: source ids and cluster ids the user has already been sent. They come from the Briefing history, and the list is empty without one.

**Out:** about 10–12 sources (proposal, Gen #13), each with its title, site, date, the summary written at ingestion and its best-matching chunks (proposal, Gen #17), and the interest it answers. The writer may cite only these sources, by id.

## The steps

### 1. Build a query per interest and embed it

One query per interest, because a single embedding of the whole profile blurs several topics together (proposal, Gen #7). The query is embedded with the same `Embedder` ingestion used, so query and chunk vectors come from the same model.

- **Open:** whether the position also becomes a query (Gen #5), and whether free-text interests are mapped to a shared list so users with the same interest can share work (Gen #6). Query embeddings per interest are worth caching (Gen #8). Writing a sample article to search with (HyDE) is a later experiment.

### 2. Search inside the window

A filtered similarity search over the chunk vectors: the most similar chunks published between `window_start` and `as_of`. Everything it filters or groups on is a field of the `VectorRecord` ingestion stored, so it needs no second lookup. Only `indexed` sources are searchable. Undated sources were never embedded. Flagged sources never reach a briefing: their vectors are marked `flagged`, and the search filters them out. Chunks are then grouped by their source.

- **Decided:** the date filter is applied here and checked again before the briefing is saved (G1).
- **Proposals:** location is a soft boost, not a filter, since a London founder still needs US funding news (Gen #10). Regions use the same codes as ingestion, and the profile's location is mapped to them (London → `GB`). Keyword search alongside vector search is off at first, and later a dashboard experiment for acronyms like CMS and FDA (Gen #12).

### 3. Rerank (reopened)

An LLM scoring the top ~30 candidates by their summaries was proposed, shared once a day per interest. Now that retrieval runs per user, reranking per user would mean about 5M extra LLM calls a day at the target, plus about 4 s per briefing. The options are: rerank shared per normalised interest and filter each user's results against it, use a non-LLM reranker, or skip reranking (Gen #11).

### 4. Merge the interests

The per-interest lists become one list for the user (proposal, Gen #9):

- **Fuse** the rankings with Reciprocal Rank Fusion (RRF).
- **Collapse near-duplicates** by `cluster_id`, keeping the primary source. The others can be listed as "also reported by".
- **Keep a minimum per interest**, so no interest disappears. When an interest has no news, the briefing says so instead of filling the space with weaker items (G3).
- **Drop everything in `exclude`**, by source id and by cluster id, before choosing (decided, G13). This is the one place the "never send the same source twice" rule lives.

### 5. Hand to the writer

Each chosen source is looked up in the Index DB for its title, site, date and summary, and sent with its best chunks. The writer gets a fixed list of ids and can cite only those, so it can't cite anything retrieval didn't choose (proposal, Gen #16). Writing, rendering and the final check are the second half of Generate and are out of scope for this page.

## What holds across every step

- **Fresh.** Only sources inside `[window_start, as_of]`. Retrieval never works out the window itself.
- **Per user, nothing per source.** Cleaning, dating, summarising, embedding and grouping were all done at ingestion. Retrieval only queries.
- **No repeats.** `exclude` is honoured in the merge, even when it is empty.
- **Swappable and offline.** Embedder, vector store and any reranker sit behind interfaces with fakes, so the whole step runs in tests without the network.
- **Logged.** Each run records the candidates, their scores and the sources chosen, for the dashboard (G12).

## Scale and speed

The target is 1,000,000 users with about 5 interests each: about 5M filtered searches a day, mostly early in the morning, or roughly 700 a second at peak. Ingestion sizes the vector store for that. Measured once on the sample, embedding 6 queries took 0.2–0.5 s and searching about 4,000 chunks took about 1.5 ms. Retrieval is a small part of a briefing's time; writing it takes over 95%.
