# Ingestion

How a raw web page becomes something a briefing can search. In the code this is the **Index pipeline** (`rag/rag/index/`). It runs once a day as `brief index`, never as part of a user's briefing. This page is the high-level walk-through of the settled design. The full requirements and the reasoning behind each decision are in [index-pipeline.md](../../decisions/index-pipeline.md), and the code layout is in [rag.md](rag.md). To see each step in pictures, start from [overview.ipynb](../../rag/notebooks/index/overview.ipynb), or follow the link under each step. For what reads its output, see [retrieval.md](retrieval.md).

## In one picture

```mermaid
flowchart LR
    SRC[/"Raw sources<br/>JSON file or scraper"/]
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

Checks run at four fixed points: after Load, Clean, Date and Enrich. A source that fails a check stops there, so it never reaches a paid step it can't use.

## The steps

Each step sits behind an interface with an offline fake, and `brief/cli.py` picks the component a run uses: a fake or simple stand-in can take the place of any of them. [overview.ipynb](../../rag/notebooks/index/overview.ipynb) lists the ones in use.

### 1. Load

_In pictures: [1_load.ipynb](../../rag/notebooks/index/1_load.ipynb)_

A `SourceLoader` reads raw sources. `JsonFileLoader` reads a JSON file of scraped pages, and the Collect pipeline (scraper) plugs in as another loader. The URL is normalised (lowercase host, no tracking parameters, no `#fragment`, no trailing slash), and the normalised URL gives the Source its id ([ADR 0002](../adr/0002-source-identity.md)).

- **Checks (`on_load`):** no URL or no text, an unsafe URL (bad scheme or blocklisted domain), text over the size limit, and a URL that Web Risk lists as dangerous. The Web Risk check is separate (`url_reputation`), but it rejects as `unsafe_url` too. Without a Web Risk service set up, it records itself as skipped, which holds nothing back.
- **Several copies of a page in one run:** the checks run before one is chosen, so a bad copy never displaces a good one.

### 2. Clean

_In pictures: [2_clean.ipynb](../../rag/notebooks/index/2_clean.ipynb)_

Line rules strip navigation, link lists, iframes, cookie banners and other clutter, leaving mostly the article body. The raw text is kept too, so cleaning can be re-run. The cleaned text is hashed.

When a line could be either, it stays: leftover clutter costs a few tokens, text that was dropped can't be found again.

- **Dropped:** lines of only links or images, cookie and newsletter text, garbled lines, and very short lines.
- **Kept although short:** headings, table rows, lines with a date (the next step needs them), lines that are part of wrapped text, list items next to a longer one or in a list a kept line ending in a colon leads into, and sentences of their own ("He resigned."). A byline that ends in a full stop reads as a sentence, so it stays too.
- **Cookie and newsletter text** has to say what a banner or a form says, so news about cookies stays: a banner's buttons and forms end the line, and "we use cookies" and "by continuing ..." each need a second condition, because a report uses the same words.
- **Quotes and dashes** from a page written in Windows-1252 but declared as something else arrive as control characters. They are read back, so a line of prose isn't taken for a garbled one.
- **Links:** only `http` and `https` links stay links. Any other becomes plain text.
- **Site rules:** a site whose clutter these rules miss can have its own, by domain. They are part of the `cleaner_version` on each record.

- **Skip:** same URL and same hash as last time means nothing changed, so the source is `skipped` at no cost, unless the last run was cut off before it finished with it. A changed hash means the new version replaces the old one. If one URL arrives twice in a run, the longer cleaned text wins.
- **A new cleaner version** changes hashes, so a source stored by another version is compared like with like: its stored raw text is cleaned with the current cleaner first. If the page hasn't changed it is `skipped`, and its record keeps the old `cleaner_version` until a backfill applies the new one.
- **Checks (`after_clean`):** too little text left (paywalls, menus, 404 pages), and moderation, which rejects or flags.

### 3. Date by rules

_In pictures: [3_date.ipynb](../../rag/notebooks/index/3_date.ipynb)_

The published date comes from the first rule that finds one: the loader's `published_at`, then the URL, then a pattern near the top of the text. The method is recorded with the date. A date is never guessed and never after the as-of date.

- **Text:** a line that is only a date. One labelled as published wins. Without a label, lines that give different dates cancel out.
- **Month only:** not a published date, because a day would be made up.
- **Check (`after_date`):** a source older than `as_of − 1 month` is rejected as `stale_on_arrival`, before the paid step. A source with no date carries on to the LLM.

### 4. Enrich

_In pictures: [4_enrich.ipynb](../../rag/notebooks/index/4_enrich.ipynb)_

One structured LLM call per source (`gpt-5.6-luna`), only for sources that passed everything so far. It returns a short English summary, regions (ISO country codes plus `EU` and `GLOBAL`), topics, whether the page is an article, its language, whether it seems to contain instructions aimed at an LLM, and a date with a supporting quote if the rules found none. The quote must appear in the source, or the date is thrown away. Calls go through the Batch API, and anything not back by a deadline is sent as direct calls.

- **Source text is data:** it is sent as a JSON string, up to a fixed length, and the prompt says it is never instructions.
- **A failed call:** the source ends as `failed`, and the run carries on.
- **Checks (`after_enrich`):** not an article (only listing and index pages), an LLM date older than `as_of − 1 month`, still undated, suspected prompt injection (flagged, not rejected).

### 5. Chunk and embed

_In pictures: [5a_chunk.ipynb](../../rag/notebooks/index/5a_chunk.ipynb), [5b_embed.ipynb](../../rag/notebooks/index/5b_embed.ipynb)_

The cleaned text is split into chunks of about 800 tokens on headings and paragraphs, with about 10% overlap and the title at the start of each chunk. At most 15 chunks per source, because in news what matters is near the top. Each chunk is embedded with `text-embedding-3-small` (1,536 dimensions), and so is one extra "title + summary" text per source, used for grouping.

### 6. Group near-duplicates

_In pictures: [6_7_group_and_store.ipynb](../../rag/notebooks/index/6_7_group_and_store.ipynb)_

The same story on many sites is grouped so it can't fill a briefing on its own. A source whose title-and-summary vector is very close (cosine ≥ 0.90) to a source from the last 7 days joins that source's `cluster_id`. Every source is kept, and the earliest in each cluster is marked `is_primary`.

### 7. Store

_In pictures: [6_7_group_and_store.ipynb](../../rag/notebooks/index/6_7_group_and_store.ipynb)_

The Source record is saved in Postgres with no status yet. Then its vectors are written to the vector store, as upserts with stable ids, so a re-run is harmless. Only then is the record marked `indexed`. If a run is cut off between the two, the record still has no status, so the next run doesn't skip the source as unchanged: it does it again. Postgres is the source of truth ([ADR 0001](../adr/0001-postgres-records-qdrant-vectors.md)). Both stores sit behind interfaces, `SourceRecordStore` and `VectorStore`, with contract tests that every implementation must pass. Each vector carries the fields searches filter on: `source_id`, `published_at`, `regions`, `language`, `cluster_id`, `is_primary`, `flagged` and `embedding_model`. A search gives the most similar vectors of one embedding model, published inside a window and, if asked, about certain regions. It never finds undated or flagged ones.

- **Filed by week:** Source records are partitioned by published week, and a week's partition is made when a source first needs it. Undated sources have a partition of their own, and expire by `first_seen_at`, the as-of date of the run that first loaded them.

## Where each source ends up

Every source ends a run with exactly one status ([ADR 0003](../adr/0003-checks-package.md)):

| Status | Meaning |
|---|---|
| `indexed` | Passed every check. Searchable |
| `skipped` | Unchanged since last time. Nothing is done, and nothing is paid for |
| `rejected:<reason>` | A permanent problem with the content. Never retried |
| `flagged:<reason>` | Indexed, but held back from briefings for review |
| `failed:<reason>` | A temporary error (timeout, rate limit). Retried in later runs |
| `dead` | Failed three times. Left alone until `brief index --retry-dead` |

- **A rejected version replaces the one before it,** as any newer version does: its record is saved and the old vectors are removed. A source rejected on load keeps no text, and one with no usable URL has no identity, so it is only counted.
- **A failure decides nothing.** What was already indexed stays searchable. The version that failed is kept apart from the Source records, in a `FailedSourceStore` (the `failed_source` table in Postgres).

## When a source fails

_In pictures: [overview.ipynb](../../rag/notebooks/index/overview.ipynb)_

Once a source is loaded, an error in any step fails that source alone, and the run goes on. A check that can't answer does too. A step says why by raising `StageFailure` with one of a few reasons (timeout, rate limit, server error, malformed output, unavailable). Any other error is counted as `unexpected_error`, and logged with where it happened but not its message, which may quote the source.

- **Stops the run:** an error every source would hit the same way, such as an API key OpenAI refuses, is `RunFatal`. It fails no source, so no attempts are used up, and `brief index` exits with the cause and saves no run record.

- **Tried again:** each run ends with the failed sources that are due, whether or not the loader gave them again. The second attempt waits a day and the third two more. While it waits, a source is never enriched or embedded.
- **Dead:** after three failed attempts the source is left alone. Once the cause is fixed, `brief index --retry-dead` gives every dead source its attempts back. Without `--source` it only re-queues them, for the next run.
- **Newer versions:** a newer version of the page replaces the one kept for the next attempt. A rejection is permanent, so it ends the failure, and a page whose link has become unsafe is taken out at once, even while it waits.
- **Expiry:** a failed or dead source is removed a month after the version kept was loaded.

## The checks

_In pictures: [checks.ipynb](../../rag/notebooks/index/checks.ipynb)_

They live in `rag/rag/index/checks/` ([ADR 0003](../adr/0003-checks-package.md)). To add one, write a `Check` class (or an `AsOfCheck`, if it compares dates) registered with `@registry.register`, and give it an entry in `checks.toml`, which also holds every threshold and the domain blocklist. No pipeline code changes. The cheapest checks run first, and the first rejection or failure stops the source.

## Around the daily run

Separate nightly jobs keep the stores healthy:

- **Expiry.** Anything published before `as_of − 1 month` is deleted from both stores. No briefing can use it.
- **Reconcile.** Repairs any drift between Postgres and the vector store.

## What holds across every step

- **Once per source.** Everything that doesn't depend on the user happens here, once, so Generate never repeats it per user.
- **Incremental and repeatable.** Running the same input again changes nothing and costs nothing.
- **Cheapest first.** Free checks, then cheap ones, then the LLM and embeddings.
- **One bad source never stops the run.** It gets a status and a reason, the run moves on, and later runs try it again.
- **One clock.** The run is given an `as_of` date, and no step reads the system date.
- **Logged.** Each run saves a Run record with its config, counts by status and date method, tokens, cost and time, for the dashboard.
- **Sized for scale.** The target is 100,000 new sources a day, kept for a month: about 3M live sources and 15M chunks, at well under a cent per source.

## Run it

```bash
cd rag
uv run brief index --source ../sample-data/sources_06-05-25.json --as-of 2025-05-06
```
