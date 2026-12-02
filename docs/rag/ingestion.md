# Ingestion

How a raw source becomes something Generate can search: the **Index pipeline** (`rag/rag/index/`), run as `brief index`, once per source. Each step is shown in its notebook, starting from [overview.ipynb](../../rag/notebooks/index/overview.ipynb).

```mermaid
flowchart LR
    SRC[/"Sources"/] --> L["1 Load"] --> C["2 Clean"] --> D["3 Date"] --> E["4 Enrich"] --> CE["5 Chunk + embed"] --> G["6 Group"] --> ST["7 Store"]
    ST --> V[("Qdrant")]
    ST --> R[("Postgres")]
```

Checks run after Load, Clean, Date and Enrich. A source that fails one stops there, so it never reaches a paid step.

## The steps

### 1. Load

A `SourceLoader` reads raw sources (`JsonFileLoader` today). The normalised URL is the source's id ([ADR 0002](../adr/0002-source-identity.md)). Checks: no URL or text, an unsafe URL, text over the size limit.

### 2. Clean

Line rules strip navigation, link lists, cookie banners and other clutter, and the cleaned text is hashed. When in doubt a line stays: clutter costs a few tokens, but dropped text is lost. The same URL and hash as last time means the source is `skipped` at no cost. Checks: too little text left, moderation.

### 3. Date by rules

The first rule that finds a date wins: the loader's date, then the URL, then the text. A date is never guessed. Check: older than a month before `as_of` is `stale_on_arrival`, before any paid step.

### 4. Enrich

One structured LLM call per source: summary, regions, topics, whether it is an article, its language, signs of prompt injection, and a date with a supporting quote if the rules found none. Source text is passed as data, never as instructions. Checks: not an article, still undated, suspected injection (flagged).

### 5. Chunk and embed

Chunks of about 800 tokens on headings and paragraphs, at most 15 per source, each embedded with `text-embedding-3-small`. One extra "title + summary" vector per source is used for grouping.

### 6. Group near-duplicates

Sources whose title-and-summary vectors are very close, within 7 days, share a `cluster_id`, so one story can't fill a briefing. The earliest is the primary source.

### 7. Store

The record goes to Postgres first, then the vectors to Qdrant, and only then is the source marked `indexed`. A run cut off in between is redone by the next one ([ADR 0001](../adr/0001-postgres-records-qdrant-vectors.md)).

## Where each source ends up

| Status | Meaning |
|---|---|
| `indexed` | Searchable |
| `skipped` | Unchanged since last time |
| `rejected:<reason>` | A permanent problem. Never retried |
| `flagged:<reason>` | Indexed, but held back for review |
| `failed:<reason>` | A temporary error. Retried after a day, then two more |
| `dead` | Failed three times. `brief index --retry-dead` re-queues it |

One bad source never stops a run. An error every source would hit, such as a refused key, stops it instead.

## The checks

Checks live in `rag/rag/index/checks/` ([ADR 0003](../adr/0003-checks-package.md)). To add one, register a `Check` class and give it an entry in `checks.toml`, which holds every threshold. No pipeline code changes.
