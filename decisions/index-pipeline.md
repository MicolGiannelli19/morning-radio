# Index pipeline: requirements and open decisions

The Index pipeline turns raw sources into a store that the [Generate pipeline](generate-pipeline.md) can query. For now it runs as `brief index` over the sample file. At scale it becomes a worker that indexes each source as it arrives. It never runs as part of a user's briefing.

The options behind each proposal, with sources, are in [rag-pipeline-options.md](rag-pipeline-options.md), including its "Designing for scale" section. Where the pipelines run is covered in [process-layout-options.md](process-layout-options.md).

## Where it sits

| # | Pipeline | Command | Status |
|---|---|---|---|
| 3 | Collect: scrape the web into sources | a background worker feeding a queue | Optional, later |
| **1** | **Index: clean, date, chunk, embed, store** | `brief index` now, a queue-fed worker at scale | **This document** |
| 2 | Generate: one profile + the index → a Briefing | `brief generate` | [generate-pipeline.md](generate-pipeline.md) |

## Size: design for scale, not for the sample

`sources_06-05-25.json` shows what raw sources look like, not how many there will be. The Index pipeline must handle a constant stream of sources, for many users. The sample is for tests and the demo.

The real target is decision 1 below. Until it is set, [rag-pipeline-options.md](rag-pipeline-options.md) uses an example of 10,000 new sources a day. At that rate:

- about 50,000 new chunks a day, and about 1.5M chunks inside a one-month window;
- about $1 a day for embeddings;
- about $15 a day for an LLM read of every source, or about half that through the Batch API.

## Input and output

**Input:** web sources in the format of `sources_06-05-25.json`, which is `{"reference_by_id": {uuid: {source_type, url, title, description, text}}}`. For now the input is that file. Later it is a stream from the Collect pipeline, coming in through the same loader interface.

What the sample shows about the raw text:

- `text` is raw scraped Markdown full of navigation links and iframes. A simple line filter keeps about 60% of the tokens.
- Some pages are longer than the embedding model's limit of 8,192 tokens (56 of 273).
- The same URL can appear more than once with different text (5 of 273).
- There is no published-date field. Some sources have the date in the URL (39 of 273), and many more have it near the top of the text (142 of 273).

**Output:**

- One **Source** row per web page: normalised URL, title, raw and cleaned text, published date, how the date was found, region, summary and a content hash.
- Several **Chunk** rows per Source, each with its embedding and the name of the model that made it.
- A **Run** record for each run or batch: config, counts, tokens, cost and time.

The store must answer three kinds of query: "chunks most similar to this text, published inside this window", "sources published between these dates" and "this source by id or URL".

## Already decided

- The pipeline is its own package and never imports FastAPI or the app's database models. The API never starts an indexing run.
- Every component sits behind an interface and can be swapped: loader, cleaner, date extractor, chunker, embedder, store.
- Every module has tests, and they run offline with fakes.
- Embeddings come from an OpenAI embedding model. The LLM is GPT-5.6 luna.
- The first version runs as a command (B1). The worker is a loop around the same `index` function.

## Core requirements

- **I1 Load.** Sources come in through a `SourceLoader` interface. The JSON file is its first implementation, and a queue consumer fed by the Collect pipeline becomes another.
- **I2 Clean.** Remove navigation, link lists, iframes and other page clutter so that mostly the article body is left. Keep the raw text as well, so cleaning can be re-run and audited.
- **I3 Date.** Give every Source the date it was published and record how it was found (URL, text or LLM). A source with no date is marked as undated, never given a guessed date.
- **I4 Chunk and embed.** Split cleaned text into chunks that fit the embedding model and embed them with an OpenAI embedding model. Every chunk points back to its Source.
- **I5 Queryable at scale.** Similarity search combined with a date filter must stay fast as the history grows. Searching the one-month window must cost about the same whether the store holds one month or five years.
- **I6 Incremental and repeatable.** Sources are processed one at a time or in small batches, as they arrive. Running the same source through again changes nothing and costs nothing. Only new or changed sources are processed.
- **I7 Once per source.** All work that doesn't depend on the user (cleaning, dating, summarising, tagging, embedding) happens here, once per source. The Generate pipeline never repeats it for each user.
- **I8 Near-duplicates.** The same story published on many sites is detected and grouped, so it can't fill a briefing on its own.
- **I9 One bad source doesn't stop the run.** A source that fails is marked as failed with a reason, and it is retried later.
- **I10 Swappable and tested offline.** Each component has the real implementation and a test fake. Cleaning and dating are tested against a set of real sources with expected results.
- **I11 Logged.** Each run records its config (models, chunk size, prompt version) and its counts: loaded, cleaned, dated by each method, undated, duplicates, failed, chunks, tokens, cost and time. The evaluation dashboard reads these.
- **I12 Cost per source.** The target is well under one cent per source, including the LLM read. The research estimates about $0.0016.

## Still to define

Each item gives the research's proposal, which is not yet a decision.

### Scale

1. **The target.** How many new sources a day and how much history to keep, for example 10,000 a day with 12 months kept. Every sizing choice below depends on this.

### Storage

2. **Where the store lives.** Proposal: `source`, `chunk` and `run` tables in Postgres with pgvector. `source` and `chunk` are partitioned by published month, so a search only touches the months inside the window. Add an HNSW vector index from the start, with iterative scans so the date filter still returns enough rows. The Docker image changes to `pgvector/pgvector:pg18`. Keep the `SourceStore` interface so the store can move to its own database or a dedicated vector database (such as Qdrant) if load demands it. Measure before switching.
3. **Same database as the app, or a separate one.** Starting in the app's Postgres is simplest. A separate database keeps a busy indexing worker from slowing down the app.
4. **Who owns the schema.** Either the app's Alembic migrates the pipeline's tables, or the pipeline package owns its own migrations. Letting the pipeline own them keeps it independent of the app.
5. **How long data is kept.** What happens to partitions older than the window: keep them searchable, move them to cheaper storage, or drop their embeddings.

### Identity and duplicates

6. **Source identity.** Proposal: identify a Source by its normalised URL and detect changes with a content hash. Decide what happens when the same URL comes back with different text: replace it, keep both as versions, or keep the longer one.
7. **Near-duplicate detection.** Proposal: compare a new source's embedding with recent sources and group those above a similarity threshold. MinHash on the text is the alternative. Decide the threshold, and whether a group keeps one source or all of them with one marked as primary. Each Source stores its group's `cluster_id`. Generate uses it so a user isn't sent the same story twice from different sites (Generate G13).

### Cleaning and chunking

8. **Cleaning rules and what "clean enough" means.** Proposal: simple line rules (drop link-heavy lines, iframes, cookie banners and very short lines). trafilatura and Readability don't fit, because they only accept HTML. Decide how to judge the result, for example a hand-checked sample from each site.
9. **Chunk size and shape.** Proposal: about 800 tokens, split on headings and paragraphs, with a small overlap and the source title at the start of each chunk.

### Dates

10. **The order of date methods.** Proposal: take the date from the URL first, otherwise ask the LLM. The LLM must quote the text it found the date in, and its date is accepted only if that quote appears in the source. Dates in the future are rejected.
11. **What happens to undated sources.** Proposal: keep them in the store, leave them out of briefings and count them on the dashboard. The alternative is to include them, marked "date unknown".

### Enrichment

12. **What the LLM extracts from each source.** Proposal: one call per source that returns the date with its quoted evidence, a region, topics, whether the page is an article, and a short summary. The Generate pipeline uses the summary, region and topics.
13. **Calling the API directly or through the Batch API.** Direct calls make sources available within minutes. The Batch API is about half the cost but takes up to 24 hours. Since briefings are written once a day, the Batch API probably fits, if it finishes before the nightly cut-off.
14. **Region values.** For example `US`, `UK`, `EU`, `Global`, `Other`.

### Embeddings

15. **Embedding model.** Proposal: start with `text-embedding-3-small` (1,536 dimensions) and compare it with `-large` on the dashboard. A model change means re-embedding every chunk inside the window, so each chunk records which model embedded it.
16. **When to re-index.** Decide what triggers re-processing an existing source: changed content, a new embedding model, or a new version of the cleaning or enrichment prompt.

### Testing

17. **Test fixtures.** Pick about 10 real sources from the sample that cover the awkward cases (date in the URL, date only in the text, no date, very long, duplicate URL, mostly navigation) and write down the expected cleaned text and dates for each.

## Out of scope for now

- The Collect pipeline (scraping) itself.
- Exporting to a warehouse or Parquet files for analytics.
