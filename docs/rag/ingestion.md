# Ingestion

How a raw web page becomes something a briefing can search. In the code this is the **Index pipeline** (`rag/rag/index/`). It runs once a day as `brief index`, never as part of a user's briefing. This page is the high-level walk-through. The full requirements and the reasoning behind each decision are in [index-pipeline.md](../../decisions/index-pipeline.md), and the code layout is in [rag.md](rag.md). To see each step in pictures, start from [overview.ipynb](../../rag/notebooks/index/overview.ipynb), or follow the link under each step. For what reads its output, see [retrieval.md](retrieval.md).

## In one picture

```mermaid
flowchart LR
    SRC[/"Raw sources<br/>JSON file now · scraper later"/]
    subgraph IDX["Index · once per source · cheapest steps first"]
        L["1 Load<br/>normalise URL"] --> C["2 Clean<br/>hash the text"] --> D["3 Date<br/>by rules"] --> E["4 Enrich<br/>one LLM read"] --> CE["5 Chunk + embed"] --> G["6 Group<br/>near-duplicates"] --> ST["7 Store"]
    end
    SRC --> L
    ST --> V[("Index vectors · VECTOR STORE<br/>Qdrant")]
    ST --> R[("Index DB · POSTGRES relational<br/>Source records + statuses")]
    RUN[/"Run record<br/>counts · cost · time"/]
    IDX -.-> RUN

    class L,C,D,E,CE,G,ST pipe
    class SRC,RUN file
    class V vector
    class R store
    classDef pipe fill:#ede9fe,stroke:#6d28d9,color:#2e1065
    classDef store fill:#fef3c7,stroke:#b45309,color:#3b2005
    classDef vector fill:#ccfbf1,stroke:#0f766e,stroke-width:3px,color:#042f2e
    classDef file fill:#f5f5f4,stroke:#78716c,color:#1c1917
```

Checks run at three fixed points: after Load, after Clean and after Enrich. A source that fails a check stops there, so it never reaches a paid step it can't use.

## The steps

Each step sits behind an interface with an offline fake. "Built today" says what the walking skeleton (MIC-31) has. The rest is decided but still to build.

### 1. Load

_In pictures: [1_load.ipynb](../../rag/notebooks/index/1_load.ipynb)_

A `SourceLoader` reads raw sources: the sample JSON file now, the Collect pipeline (scraper) later. The URL is normalised (lowercase host, no tracking parameters, no `#fragment`, no trailing slash), and the normalised URL gives the Source its id ([ADR 0002](../adr/0002-source-identity.md)).

- **Checks (`on_load`):** no URL or no text, an unsafe URL (bad scheme, blocklisted domain, Web Risk match), text over the size limit.
- **Built today:** `JsonFileLoader`, URL normalisation, source ids and every `on_load` check. Web Risk is an interface with a fake: with no real service set up, its check records itself as skipped.
- **Several copies of a page in one run:** the checks run before one is chosen, so a bad copy never displaces a good one.

### 2. Clean

_In pictures: [2_clean.ipynb](../../rag/notebooks/index/2_clean.ipynb)_

Line rules strip navigation, link lists, iframes, cookie banners and other clutter, leaving mostly the article body. The raw text is kept too, so cleaning can be re-run. The cleaned text is hashed.

- **Skip:** same URL and same hash as last time means nothing changed, so the source is `skipped` at no cost. A changed hash means the new version replaces the old one. If one URL arrives twice in a run, the longer cleaned text wins.
- **Checks (`after_clean`):** too little text left (paywalls, 404 pages), and moderation, which rejects or flags.
- **Built today:** a pass-through cleaner, hashing, skip-if-unchanged and longest-wins.

### 3. Date by rules

_In pictures: [3_date.ipynb](../../rag/notebooks/index/3_date.ipynb)_

The published date comes from the first rule that finds one: the loader's `published_at`, then the URL, then a pattern near the top of the text. The method is recorded with the date. A date is never guessed.

- **Gate:** a source older than `as_of − 1 month` is rejected here as `stale_on_arrival`, before the paid step.
- **Built today:** the URL rule only.

### 4. Enrich

_In pictures: [4_enrich.ipynb](../../rag/notebooks/index/4_enrich.ipynb)_

One structured LLM call per source (`gpt-5.6-luna`), only for sources that passed everything so far. It returns a short English summary, regions (ISO country codes plus `EU` and `GLOBAL`), topics, whether the page is an article, its language, whether it seems to contain instructions aimed at an LLM, and a date with a supporting quote if the rules found none. The quote must appear in the source, or the date is thrown away. Calls go through the Batch API, and anything not back by a deadline is sent as direct calls.

- **Checks (`after_enrich`):** not an article, still undated, suspected prompt injection (flagged, not rejected).
- **Built today:** a fake enricher with no LLM.

### 5. Chunk and embed

_In pictures: [5a_chunk.ipynb](../../rag/notebooks/index/5a_chunk.ipynb), [5b_embed.ipynb](../../rag/notebooks/index/5b_embed.ipynb)_

The cleaned text is split into chunks of about 800 tokens on headings and paragraphs, with about 10% overlap and the title at the start of each chunk. At most 15 chunks per source, because in news what matters is near the top. Each chunk is embedded with `text-embedding-3-small` (1,536 dimensions), and so is one extra "title + summary" text per source, used for grouping.

- **Built today:** fixed-size character chunks (still capped at 15) and a fake, hash-based embedder.

### 6. Group near-duplicates

_In pictures: [6_7_group_and_store.ipynb](../../rag/notebooks/index/6_7_group_and_store.ipynb)_

The same story on many sites is grouped so it can't fill a briefing on its own. A source whose title-and-summary vector is very close (cosine ≥ 0.90) to a source from the last 7 days joins that source's `cluster_id`. Every source is kept, and the earliest in each cluster is marked `is_primary`.

- **Built today:** every source is its own cluster.

### 7. Store

_In pictures: [6_7_group_and_store.ipynb](../../rag/notebooks/index/6_7_group_and_store.ipynb)_

The vectors are written to the vector store first, as upserts with stable ids, so a re-run is harmless. Only then is the Source record marked `indexed` in Postgres, which is the source of truth ([ADR 0001](../adr/0001-postgres-records-qdrant-vectors.md)). Each vector carries the fields searches filter on: `source_id`, `published_at`, `regions`, `language`, `cluster_id`, `is_primary`, `flagged` and `embedding_model`.

- **Built today:** in-memory versions of both stores, behind `SourceRecordStore` and `VectorStore`, with shared contract tests.

## Where each source ends up

Every source ends with exactly one status ([ADR 0003](../adr/0003-checks-package.md)):

| Status | Meaning |
|---|---|
| `indexed` | Passed every check. Searchable |
| `skipped` | Unchanged since last time. Nothing is done, and nothing is paid for |
| `rejected:<reason>` | A permanent problem with the content. Never retried |
| `flagged:<reason>` | Indexed, but held back from briefings for review |
| `failed:<reason>` | A temporary error (timeout, rate limit). Retried in later runs |
| `dead` | Failed three times. Shown on the dashboard |

- **A rejected version replaces the one before it,** as any newer version does: its record is saved and the old vectors are removed. A source rejected on load keeps no text, and one with no usable URL has no identity, so it is only counted.
- **A failure changes nothing.** What was already indexed stays, and the next run tries again. Attempt counts, delays and `dead` are still to build (MIC-35).

## The checks

_In pictures: [checks.ipynb](../../rag/notebooks/index/checks.ipynb)_

They live in `rag/rag/index/checks/` ([ADR 0003](../adr/0003-checks-package.md)). To add one, write a `Check` class registered with `@registry.register`, and give it an entry in `checks.toml`, which also holds every threshold and the domain blocklist. No pipeline code changes. The cheapest checks run first, and the first rejection or failure stops the source.

## Around the daily run

Separate nightly jobs keep the stores healthy (not built yet):

- **Expiry.** Anything published before `as_of − 1 month` is deleted from both stores. No briefing can use it.
- **Reconcile.** Repairs any drift between Postgres and the vector store.
- **Retry.** Re-runs `failed` sources with growing delays.

## What holds across every step

- **Once per source.** Everything that doesn't depend on the user happens here, once, so Generate never repeats it per user.
- **Incremental and repeatable.** Running the same input again changes nothing and costs nothing.
- **Cheapest first.** Free checks, then cheap ones, then the LLM and embeddings.
- **One bad source never stops the run.** It gets a status and a reason, and the run moves on.
- **One clock.** The run is given an `as_of` date, and no step reads the system date.
- **Logged.** Each run saves a Run record with its config, counts by status and date method, tokens, cost and time, for the dashboard.
- **Sized for scale.** The target is 100,000 new sources a day, kept for a month: about 3M live sources and 15M chunks, at well under a cent per source.

## Run it

```bash
cd rag
uv run brief index --source ../sample-data/sources_06-05-25.json --as-of 2025-05-06
```
