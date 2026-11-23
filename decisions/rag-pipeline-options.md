# RAG pipeline options

How the pipeline turns `sources_06-05-25.json` into one cited Markdown briefing per profile: where sources are stored, how they are cleaned, dated, searched and ranked, and how the briefing is written. The process layout (commands, not a worker) is already settled in [process-layout-options.md](process-layout-options.md#decision). "Requirement N" below means the numbered requirements in [requirements.md](requirements.md); "R1, R2…" are the pipeline requirements in the next section.

Every fact about a tool, model, price or limit links to the page it comes from. Numbers about our data come from small local scripts run on the sources file. Anything I could not confirm from a primary source is marked **(not verified)**.

## The data, measured

| Measure | Value | How |
|---|---|---|
| Records | 273, all `web_results`; fields `source_type, url, title, description, text` | local script |
| Duplicate URLs | 5 URLs appear twice, each time with **different** text | local script |
| Tokens, raw `text` | 1.81M total, median 3.6k, max 80k; 56 records over 8,192 tokens | `tiktoken` `cl100k_base`, the encoding tiktoken maps `text-embedding-3-small` to |
| Share of characters inside Markdown links | median 35%, 75th percentile 54% | local script |
| Records containing an `<iframe>` | 74 | local script |
| After a simple line filter (drop lines that are >50% link text, iframes, near-empty lines) | 1.08M tokens (60% of raw), median 1.75k, 31 records still over 8,192 tokens, ~1,500 chunks of 800 tokens | local script |
| Date in the URL (`/YYYY/MM/`) | 39 | local script |
| A full date (`May 5, 2025`, `5 May 2025`, `2025-05-05`) anywhere in the text | 224 | local script; includes dates in nav links and related-article lists |
| A full date in the first 1,500 characters of the filtered text | 142 | local script; likely but not certainly the publication date |
| A date in the title or description | 13 | local script |

The tokenizer for GPT-5.6 luna is not documented on its model page, so LLM token counts here are estimates.

## 1. Core requirements

Functional:

- **R1 Freshness.** A briefing uses only sources dated between `as_of − 1 month` and `as_of`, where `as_of` is the newest source date (6 May 2025, so the window starts 6 April 2025). `as_of` is a parameter, never `today()`. Undated sources follow one explicit policy.
- **R2 Relevance.** Sources are picked for the profile's interests and role. Location (USA, London) shapes the choice but does not need to be a hard filter.
- **R3 Citations.** Every claim cites a source, and every citation resolves to a real URL from the store that is inside the R1 window.
- **R4 Markdown.** The output is a readable Markdown morning briefing.
- **R5 Profile snapshot.** Each briefing stores the profile it was built from and the run that built it (see [CONTEXT.md](../CONTEXT.md)).

Non-functional:

- **R6 Swappable.** Source loader, cleaner, date extractor, embedder, store and LLM each sit behind an interface.
- **R7 Testable offline.** Every module has unit tests that run with fakes and no network.
- **R8 Cost and time per unit, not per file.** Indexing costs a fraction of a cent per source, and a briefing costs cents and takes seconds. Total cost grows in line with sources and users, never faster. See "Designing for scale" below.
- **R9 Reproducible, logged runs.** Each index and generate run records its config (models, prompt version, retrieval settings), selected sources, token usage and latency, for the evaluation dashboard (Requirement 9).
- **R10 Stream-ready.** The stored source format is easy to query and accepts new sources one at a time (idempotent upserts, incremental indexing), so a scraping worker can be added later without a redesign.
- **R11 Many users.** The design must serve many users with free-text interests and a constant stream of sources. The sample file and the two task profiles are test data, not the target size.

## Designing for scale

> **Correction (17 Nov 2026).** `sources_06-05-25.json` is a sample of what raw sources look like, not the size of the project, and the product must serve many users. The recommendations in section 2 were first sized for 273 sources and 2 users. This section says what changes. Where section 2 disagrees with it, this section wins.

### An example target, until a real one is set

The real target is still an open question (section 4). To make the numbers concrete, this section assumes **10,000 users and 10,000 new sources a day**. The per-unit figures come from the estimates in section 2 and the timings in [process-layout-options.md](process-layout-options.md).

| | Per unit | Per day at the example target | Notes |
|---|---|---|---|
| Embed a source | about $0.0001 | about $1 | ~5 chunks per source, so ~50k chunks a day and ~1.5M inside a one-month window |
| Enrich a source with the LLM (date, region, summary) | about $0.0015 | about $15, or about half on the Batch API | |
| Generate a briefing | about $0.015–0.02, 15–25 s | about $150–200; ~56 hours of LLM time | Must run in parallel or through the Batch API. ~450M tokens a day, so the account's rate limits become a real limit (not verified for this account) |

Generating briefings is about 90% of the cost and nearly all of the time, and it grows with users. Indexing grows with sources.

### Five principles

1. **Do each piece of work once per source, never once per user.** Cleaning, dating, enrichment (summary, region, topics) and embedding all happen at index time. A briefing only retrieves, ranks and writes. This is what keeps cost per user to roughly one LLM call.
2. **Share work across users with the same interests.** Many users will type the same or similar interests ("AI", "artificial intelligence"). Normalise interests to a shared list, for example by embedding them and grouping close matches. Then the retrieval and ranking for each interest runs once per day and is cached, and each user's run only merges their interests' cached results and writes. A further step, if cost demands it, is to write each interest's section once a day and have the per-user call only personalise and assemble. That trades some personalisation for a large saving.
3. **Let the freshness window limit the search.** Briefings only use the last month. Partition `source` and `chunk` by published month and search only the partitions inside the window, so search cost depends on sources per month, not on the full history. Older partitions can move to cheaper storage or out of the vector index.
4. **Ingest continuously and only once.** Sources arrive through a queue, are upserted by normalised URL and content hash, and are indexed one at a time. At volume, the same story appears on many sites, so near-duplicates need detecting: compare embeddings above a similarity threshold, or use MinHash. Without that, one story can fill a briefing.
5. **Generate as a scheduled fan-out.** A morning briefing doesn't need to be instant. A nightly job fans out one task per user with a concurrency limit, retries, and an idempotency key per user and `as_of`. The Batch API (50% cheaper, results within 24 hours; [Batch guide](https://developers.openai.com/api/docs/guides/batch)) fits this well, provided sources are cut off the evening before.

### What changes in section 2

| Stage | Sized for the sample | Sized for many users |
|---|---|---|
| Storage (2a) | Postgres tables in the app's database | Postgres still works as the start, with `source` and `chunk` partitioned by month. Keep the `SourceStore` interface so the store can move to its own database, or a read replica, once indexing load competes with the app |
| Vector search (2b) | Exact search, no index | HNSW index from the start, with iterative scans so the date filter still returns enough rows ([pgvector README](https://github.com/pgvector/pgvector)). Search per month partition. Keep Qdrant or similar as the swap if vector load hurts Postgres. Measure before switching |
| Dates (2d) | URL regex, then the LLM | The same, but the LLM step runs through the Batch API or a cheaper model once volume makes per-call cost matter |
| Enrichment (2e) | One LLM call per source, synchronous | Through the Batch API. Optionally pre-filter first, since sources nobody's interests match need no summary |
| Retrieval (2e) | Per user | Per normalised interest per day, cached and shared. Users merge cached results |
| Rerank (2e) | LLM rerank per user | LLM rerank per interest, shared. Per user it would add about 4 s and cost per user |
| Generation (2f) | One call per user, run in sequence | One call per user, fanned out with a concurrency limit or sent through the Batch API overnight |
| Process layout | B1 commands | B1 is still the first build step. The target is B3 (task queue) or E (managed jobs) for generation, and a queue-fed indexing worker. See [process-layout-options.md](process-layout-options.md) |

## 2. Options

### a. Source storage

> **Superseded by [ADR 0001](../docs/adr/0001-postgres-records-qdrant-vectors.md).** Source records go in a Postgres server of their own, separate from the app's database, and vectors go in Qdrant. The recommendation below is kept as the reasoning at the time.

Where cleaned sources, their metadata (date, region, summary) and their chunks live.

| Option | How a continuous feed would work | Queryable | R6/R7 | R10 | Notes |
|---|---|---|---|---|---|
| Raw JSON files | Append files; re-read and dedup in code on every run | Only by loading everything | Easy to fake | Poor: no upsert, no concurrent writers | Fine as the **input** format, not as the store |
| SQLite (+ [FTS5](https://www.sqlite.org/fts5.html), [sqlite-vec](https://github.com/asg017/sqlite-vec)) | `INSERT … ON CONFLICT` upserts | SQL | Easy (file per test) | OK for one writer | A second database next to the app's Postgres. sqlite-vec is pre-v1 and warns of breaking changes |
| **Postgres tables in the app's existing database** (`source`, `chunk`, `run`) | [`INSERT … ON CONFLICT (url) DO UPDATE`](https://www.postgresql.org/docs/current/sql-insert.html); re-index only rows whose content hash changed | SQL, joins with briefings | Behind a `SourceStore` interface with an in-memory fake | Good: many writers, transactions | Already deployed by the template ([`postgres:18`](https://raw.githubusercontent.com/fastapi/full-stack-fastapi-template/master/compose.yml)); vectors and full-text search in the same place (2b) |
| Parquet + DuckDB | Write new Parquet files per batch; dedup on read or compact | SQL, very good for analytics | Easy | One writer process: DuckDB allows either one read-write process or many read-only ones ([concurrency](https://duckdb.org/docs/2.0/connect/concurrency.html)) | Good shape for a later warehouse export, awkward as the live store |
| Dedicated warehouse | Streaming inserts or batch loads | SQL at large scale | Hard to run locally | Good | Overkill for 273 documents and 2 users |

**Recommendation: Postgres tables in the app's database, owned by the `rag` package.** It is already running, handles upserts and concurrent writers, and keeps sources, chunks, vectors and runs queryable with plain SQL. The JSON file becomes one `SourceLoader` implementation; a scraper later becomes another.

The pipeline still never imports the app's models: it defines a `SourceStore` interface and ships a Postgres adapter with its own table definitions, plus an in-memory adapter for tests. Who runs the migrations for those tables is an open question (section 4).

```mermaid
erDiagram
    SOURCE ||--o{ CHUNK : "split into"
    RUN ||--o{ BRIEFING : produces
    SOURCE {
        uuid id
        text url "unique, normalised"
        text content_hash
        text title
        text clean_text
        date published_date "nullable"
        text date_method "url | text | llm | none"
        text region
        text summary
        timestamptz ingested_at
        text status "pending | indexed | failed"
    }
    CHUNK {
        uuid id
        uuid source_id
        int ordinal
        text text
        vector embedding
        text embedding_model
        tsvector tsv "generated column"
    }
    RUN {
        uuid id
        text kind "index | generate"
        jsonb config
        jsonb usage
        int latency_ms
    }
    BRIEFING {
        uuid id
        uuid run_id
        jsonb profile_snapshot
        text markdown
        jsonb citations
    }
```

`BRIEFING` lives in the app's own tables; it is shown here only to make the link to `RUN` clear.

**When to switch:** add a Parquet export (read with DuckDB) or a warehouse when analytical queries over a long history of sources start competing with the app for the database. Postgres stays the live store.

### b. Vector store and search

> **Superseded by [ADR 0001](../docs/adr/0001-postgres-records-qdrant-vectors.md).** Vectors go in Qdrant, not pgvector. pgvector stays a possible `VectorStore` for small setups. The recommendation below is kept as the reasoning at the time.

At ~1,500–2,500 chunks, any option is fast. The choice is about operations, filtering and testability.

| Option | Date filter | Keyword / hybrid | R6/R7 | R10 | Notes |
|---|---|---|---|---|---|
| In-memory numpy | In code | Write it yourself | The obvious test fake | Rebuild on every run | OpenAI embeddings are normalised to length 1, so cosine similarity is a dot product ([embeddings guide](https://developers.openai.com/api/docs/guides/embeddings)) |
| **pgvector in the existing Postgres** | SQL `WHERE` | Postgres full-text search + RRF, recommended by the pgvector README | Interface + numpy fake | Good, same upserts as 2a | See details below |
| Chroma | `where` filters with `$gt`, `$in` and similar on metadata ([docs](https://docs.trychroma.com/docs/querying-collections/metadata-filtering)) | `$contains` on documents; the filtering page mentions no BM25 or hybrid search | Embedded mode | Separate store to keep in sync with Postgres | Dates would have to be stored as numbers (not verified from docs) |
| LanceDB | Pre-filter by default, post-filter optional ([docs](https://docs.lancedb.com/search/hybrid-search)) | Built-in hybrid search, RRF by default | Embedded, file on disk | Separate store | A good choice if there were no Postgres |
| Qdrant | Payload filters | `prefetch` + `rrf` or `dbsf` fusion ([docs](https://qdrant.tech/documentation/concepts/hybrid-queries/)) | Local mode `QdrantClient(":memory:")` is meant for "development, prototyping and testing" ([client README](https://github.com/qdrant/qdrant-client)) | Good, but a second service | Worth it at millions of vectors or heavy filtering |
| FAISS | `IDSelector` restricts a search to a set of ids ([wiki](https://github.com/facebookresearch/faiss/wiki/Setting-search-parameters-for-one-query)); no metadata store | None | Easy | No storage of its own | A library, not a database |
| DuckDB `vss` | SQL | `fts` extension with `match_bm25`, but the index does not update when the table changes unless built with `incremental = 1` ([fts](https://duckdb.org/docs/2.0/core_extensions/full_text_search.html)) | Easy | Weak | HNSW persistence is experimental and "not recommended in production" ([vss](https://duckdb.org/docs/2.0/core_extensions/vss.html)) |
| OpenAI hosted vector store (file search) | Not verified | Semantic + keyword with `ranking_options.hybrid_search`; default chunks 800 tokens with 400 overlap ([retrieval guide](https://developers.openai.com/api/docs/guides/retrieval)) | Hard to fake; data leaves our database | Upload per file | Hides chunking and ranking, which the eval dashboard (Requirement 9) needs to vary |

pgvector details from its [README](https://github.com/pgvector/pgvector):

- **Exact search by default.** Without an index, pgvector does exact nearest-neighbour search "which provides perfect recall". At our size, no index is needed.
- **Index types.** HNSW (better speed and recall, slower to build, more memory, works on an empty table) and IVFFlat (faster to build, less memory, lower recall, build after loading data).
- **Filtering caveat.** With an approximate index, "filtering is applied after the index is scanned", so a strict date filter can return fewer rows than asked for. Fixes: iterative index scans (`hnsw.iterative_scan`, from 0.8.0), a B-tree index on the filter column, partial indexes or partitioning. With exact search the caveat does not apply.
- **Dimensions.** The `vector` type stores up to 16,000 dimensions but indexes only up to 2,000; `halfvec` indexes up to 4,000. `text-embedding-3-large` returns 3,072 dimensions by default, so an index on it would need `halfvec` or the API's `dimensions` parameter ([embeddings guide](https://developers.openai.com/api/docs/guides/embeddings)).
- **Hybrid.** "Use together with Postgres full-text search for hybrid search", merging with Reciprocal Rank Fusion or a cross-encoder. Postgres can keep a `tsvector` as a stored generated column with a GIN index ([text search tables](https://www.postgresql.org/docs/current/textsearch-tables.html)). Note that `ts_rank` uses no corpus-wide statistics, so it is not BM25 ([text search controls](https://www.postgresql.org/docs/current/textsearch-controls.html)).
- **Docker.** The template's `postgres:18` image would become `pgvector/pgvector:pg18` (tag listed in the README). `pgvector-python` supports SQLAlchemy and SQLModel, including `HALFVEC` ([pgvector-python](https://github.com/pgvector/pgvector-python)).

RRF scores each document as the sum of `1 / (k + rank)` over the rankings being merged, with `k = 60` ([Cormack et al., SIGIR 2009](https://cormack.uwaterloo.ca/cormacksigir09-rrf.pdf)). It needs no score calibration, so it is about ten lines of Python or SQL.

**Recommendation: pgvector in the existing Postgres, exact search, cosine distance, `text-embedding-3-small` at 1,536 dimensions,** with a numpy `InMemoryStore` as the test fake. The date filter is a plain `WHERE` clause. Add Postgres full-text search + RRF as an experiment on the dashboard rather than by default: it should help with acronyms and names (CMS, FDA, SaaS), but that is a guess until measured.

**When to switch:** add an HNSW index (with iterative scans for date filters) once exact scans become noticeably slow. My rough guess is somewhere past 100k chunks (not verified; measure first). Move to Qdrant or similar only if vector search load starts hurting the app database.

Embedding cost for the whole file is negligible: 1.81M tokens × $0.02 per 1M ≈ **$0.04** with `text-embedding-3-small`, or ≈ $0.24 with `text-embedding-3-large` at $0.13 per 1M ([pricing](https://developers.openai.com/api/docs/pricing)). Each input is limited to 8,192 tokens, 2,048 inputs and 300,000 tokens per request ([embeddings API reference](https://developers.openai.com/api/reference/resources/embeddings/methods/create)), so the long sources must be chunked anyway.

### c. Cleaning and chunking

Cleaning:

| Option | Works on our Markdown? | Cost | Notes |
|---|---|---|---|
| trafilatura | No. It takes HTML strings or LXML trees ([Python usage](https://trafilatura.readthedocs.io/en/latest/usage-python.html), [README](https://github.com/adbar/trafilatura)); Markdown is an output format only | Free | Would need the original HTML, which means re-scraping |
| Readability (Mozilla) | No. It takes a DOM document ([README](https://github.com/mozilla/readability)) | Free | Same problem; JavaScript library |
| **Line heuristics** (link density, iframes, cookie banners, very short lines) | Yes | Free, deterministic, easy to unit test | Measured above: keeps 60% of tokens. Will miss some boilerplate and sometimes drop a real line |
| LLM cleanup (rewrite the article body) | Yes | ~$0.2–0.4 for the corpus | Can paraphrase or drop facts; long pages exceed one call's useful size |

**Recommendation: line heuristics, kept as raw text plus cleaned text.** Leftover boilerplate matters little because the index-time LLM summary (2e) and the embeddings both centre on the article body. Use an LLM only as a fallback when the heuristic leaves almost nothing.

Chunking: split the cleaned text on Markdown headings and paragraphs into chunks of about 800 tokens with a modest overlap, and prefix each chunk with the source title. 800 tokens is OpenAI's own file-search default (with 400 overlap; [retrieval guide](https://developers.openai.com/api/docs/guides/retrieval)). Fixed-size, semantic or "late" chunking are dashboard experiments, not decisions to make now. Median cleaned source is ~1.75k tokens, so most sources become 2–3 chunks.

### d. Date extraction

| Method | Coverage on our data | Precision | Notes |
|---|---|---|---|
| URL patterns (`/2025/05/`, `…-2025-03-18_en`) | 39 with `/YYYY/MM/`, a few more with dates in the slug | High | A plain regex. htmldate has `extract_url_date`, but it is listed as an internal function ([core functions](https://htmldate.readthedocs.io/en/latest/corefunctions.html)) |
| htmldate `find_date` | Not usable as-is | — | Takes an HTML string, an LXML tree or a URL ([core functions](https://htmldate.readthedocs.io/en/latest/corefunctions.html)); its strongest signals are `<meta>` and `<time>` tags, which our Markdown no longer has ([docs](https://htmldate.readthedocs.io/en/latest/)). Passing a URL makes it download the page, which is re-scraping |
| In-text regex near the title, optionally `dateparser.search_dates` | ~142 have a full date in the first 1,500 cleaned characters | Medium: could be an update date, an event date or a related article | `dateparser` says its "support for date searching is limited" ([README](https://github.com/scrapinghub/dateparser)) |
| LLM extraction with Structured Outputs | All 273 | Good if it must quote its evidence | Schema such as `{published_date: string or null, evidence: string, confidence: enum}`. Structured Outputs supports `format: date` and nullable fields via a `null` union ([guide](https://developers.openai.com/api/docs/guides/structured-outputs)) |

**Recommendation: a cascade inside one `DateExtractor` interface.** URL date first. Otherwise ask the LLM, passing the URL and the regex candidates as hints, during the same index-time enrichment call as 2e. Accept the LLM's date only if its `evidence` string appears in the source text, and reject dates after `as_of`. Store `published_date`, `date_method` and `evidence` on the `source` row, so the dashboard can audit them.

**Undated sources policy:** keep them in the store, exclude them from briefings, and count them on the dashboard. This is the strict reading of "nothing more than 1 month older"; the alternative (include, flagged as undated) is an open question.

### e. Retrieval strategy from a profile

The choices, one stage at a time:

| Stage | Options | Recommendation |
|---|---|---|
| Query | One embedding of the whole profile; **one query per interest** (with role and location in the text); HyDE: have the LLM write a hypothetical article per interest and embed that ([Gao et al. 2022](https://arxiv.org/abs/2212.10496)) | One query per interest. A single profile vector blurs six topics into one direction. HyDE is a dashboard experiment |
| Merge across interests | Union; **RRF across interest rankings**; fixed quota per interest | RRF, with a small per-interest minimum so no interest disappears |
| Keyword signal | None; **Postgres full-text + RRF** | Off by default, an experiment (2b) |
| Location | Hard filter on region; **soft boost** | Soft boost from the `region` tag. A London founder still needs US AI funding news |
| Chunks to sources | **Group by source, score = best chunk** (or the sum of the top 2) | Best chunk; send the source's summary plus its matching chunks to the writer |
| Rerank | None; LLM as reranker (score 0–3 per candidate with Structured Outputs); cross-encoder, which is more accurate than a bi-encoder but slower, used to rerank the top ~100 ([Sentence Transformers](https://sbert.net/examples/cross_encoder/applications/README.html)) | LLM rerank of the top ~30 sources, using summaries. A cross-encoder would add a non-OpenAI model, which the brief may not want (open question) |
| Diversity | None; MMR, which trades relevance against similarity to sources already picked ([Carbonell and Goldstein, SIGIR 1998](https://dl.acm.org/doi/10.1145/290941.291025); paper text not machine-readable for me, formula not verified from it); per-interest quota | Per-interest quota plus dedup of near-identical sources; MMR only if briefings come out repetitive |
| How many to send | 5–30 | ~10–12 sources. Sending them costs fractions of a cent; the limit is how long a morning briefing should be |

**The non-RAG alternative.** At 273 sources, an LLM can read every source once at index time and return structured fields: `published_date`, `evidence`, `region`, `topics`, `is_article`, `summary` (5–8 sentences) and `key_facts`. Selection then becomes SQL filters and ranking.

Cost of that pass: ~1.08M input tokens × $0.20 per 1M ≈ $0.22, plus output (assumed ~500 tokens per source, reasoning included, × 273 ≈ 137k tokens × $1.20 per 1M ≈ $0.16), so about **$0.40**, or about half on the Batch API ([pricing](https://developers.openai.com/api/docs/pricing), [Batch guide](https://developers.openai.com/api/docs/guides/batch)). Reasoning tokens are billed as output tokens ([reasoning guide](https://developers.openai.com/api/docs/guides/reasoning)).

A third option is long-context stuffing: send every in-window source to GPT-5.6 luna in one call. The model accepts up to 922,000 input tokens, and prompts over 272K input tokens cost 2× input and 1.5× output ([model page](https://developers.openai.com/api/docs/models/gpt-5.6-luna)). The cleaned corpus (1.08M tokens) does not fit, and the in-window subset is unknown until dates are extracted.

| Approach | R1 freshness | R2 relevance | R3 citations | R8 cost | R10 stream-ready | Honest verdict |
|---|---|---|---|---|---|---|
| Embedding retrieval only | Needs dates anyway | Good on topic, blind to region and date | Chunk to source is direct | ~$0.04 to index | Good: embed new rows | Must still solve dates separately |
| LLM enrichment + structured filters only | Dates come out of the same call | Good if the tag taxonomy fits the interests; brittle for new interests typed into a profile | Direct | ~$0.40 to index | Good: enrich new rows | Doesn't use the required embedding model; fixed tags age badly |
| **Enrichment + embeddings (hybrid)** | From enrichment | Embeddings handle free-text interests, tags give region and "is this an article" | Direct | ~$0.45 to index | Good | **Recommended** |
| Long-context stuffing | Filter first | The model chooses, no audit trail | Hard to validate | ~$0.2+ per briefing | Poor: grows with the corpus | A useful baseline on the dashboard, not the design |

**Recommendation: enrichment + embeddings.** The enrichment call is needed anyway for dates (2d). It also yields summaries for the writer (2f) and a region tag for the soft boost. Embeddings, over chunks plus the summary, rank sources against free-text interests, which is what lets a user add an interest without re-tagging the corpus.

### f. Generation and formatting with citations

GPT-5.6 luna facts, from its [model page](https://developers.openai.com/api/docs/models/gpt-5.6-luna):

| Fact | Value |
|---|---|
| Model ID | `gpt-5.6-luna`; only that one snapshot is listed (no dated snapshot) |
| Context window | 1,050,000 tokens; 922,000 max input; 128,000 max output |
| Knowledge cutoff | 16 Feb 2026 |
| Price per 1M tokens | $0.20 input, $0.02 cached input, $1.20 output; Batch and Flex $0.10 / $0.01 / $0.60 ([pricing](https://developers.openai.com/api/docs/pricing)) |
| Endpoints | Responses, Chat Completions, Batch |
| Features | Structured Outputs, function calling |
| Reasoning effort | `none`, `low`, `medium` (default), `high`, `xhigh`, `max` |
| Positioning | "for efficient, high-volume workloads" ([latest-model guide](https://developers.openai.com/api/docs/guides/latest-model?model=gpt-5.6)) |

The [models overview](https://developers.openai.com/api/docs/models) now lists GPT-6 Luna as the current Luna model. GPT-5.6 luna still has its own model page, and the brief asks for it. I could not confirm from the docs whether GPT-5.6 accepts `temperature` or `seed` (not verified), so reproducibility (R9) means logging every input and output, not expecting identical regenerations.

Options:

| Choice | Option A | Option B | Recommendation |
|---|---|---|---|
| Shape | **Single call** over ~10–12 selected sources (summaries + matching chunks, ~20–40k tokens) | Map-reduce: summarise each source per profile, then compose | Single call. The map step already happened at index time (2e). Map-reduce only pays off if sources must be read in full per profile |
| Output | Free-form Markdown | **Structured Outputs (JSON schema), Markdown rendered in code** | Structured. Citations become data that can be validated, and layout changes don't touch the prompt |
| Citations | Model writes `[3]` in prose, validated by regex | **Each item carries `source_ids`, an `enum` built per request from the selected ids** | Enum. The model cannot cite a source it was not given. `enum` and `minItems` are supported, and a schema may hold 1,000 enum values ([guide](https://developers.openai.com/api/docs/guides/structured-outputs)) |
| API | Chat Completions | **Responses API** with `client.responses.parse(text_format=PydanticModel)` | Responses, with a Pydantic model; check for refusals and `status: "incomplete"` ([guide](https://developers.openai.com/api/docs/guides/structured-outputs)) |

Structured Outputs rules that shape the schema: every field must be `required` (optional fields are a union with `null`), every object needs `additionalProperties: false`, the root must be an object and not `anyOf`, at most 5,000 properties and 10 levels of nesting ([guide](https://developers.openai.com/api/docs/guides/structured-outputs)).

Proposed schema and rendering:

```text
Briefing {
  headline: string
  summary: string                       # 2–3 sentence "what matters today"
  sections: [ {                         # one per interest that has news
      title: string
      items: [ { text: string,          # 1–3 sentences
                 why_it_matters: string, # tied to the profile's role
                 source_ids: [enum of selected ids], minItems 1 } ]
  } ]
}
```

Code then renders Markdown: numbered citations (`[1]`, `[2]`) in the order sources first appear, and a **Sources** list with title, site, published date and URL.

A validator runs before saving, and the testing skill (Requirement 8) and the dashboard reuse it:

- every item cites at least one source;
- every cited source exists in the store and lies inside the R1 window;
- every source in the list is cited;
- the Markdown parses.

Prompt design:

- **Developer instructions** (static, in code, versioned by hash): role of a morning-briefing editor, use only the given sources, no outside knowledge, cite every item, write for this reader's role, say plainly when an interest has no news.
- **User input:** the profile (position, interests, location), `as_of`, then one block per source with id, title, site, date, summary and excerpts.
- OpenAI recommends keeping production prompts in application code, since reusable prompt objects are being deprecated ([text guide](https://developers.openai.com/api/docs/guides/text)).
- Putting the static part first allows prompt caching. It applies from 1,024 tokens on GPT-5.6 ([prompt caching](https://developers.openai.com/api/docs/guides/prompt-caching)), though with two users the saving is negligible.
- Use reasoning effort `low` or `medium`; compare on the dashboard.

Cost per briefing, estimated: ~40k input + ~5k output tokens ≈ $0.008 + $0.006 ≈ **$0.015**.

### g. Frameworks

> **Superseded by [ADR 0007](../docs/adr/0007-langchain-inside-interfaces.md).** LangChain now implements some components, behind our interfaces. The comparison below is kept as it was made.

| Option | Swappability (R6) | Offline tests (R7) | Fit with Postgres sources (2a) | Weight |
|---|---|---|---|---|
| **Plain Python + OpenAI SDK + `Protocol` interfaces** | Our own interfaces, exactly the seams we want | Hand-written fakes (deterministic hash embedder, canned LLM responses, in-memory store) | Our own tables via `pgvector-python` and SQLAlchemy | Smallest |
| LlamaIndex | Global `Settings.llm` / `Settings.embed_model` ([docs](https://developers.llamaindex.ai/python/framework/module_guides/models/llms/usage_custom/)); Responses API class `OpenAIResponses` ([source](https://github.com/run-llama/llama_index/blob/main/llama-index-integrations/llms/llama-index-llms-openai/llama_index/llms/openai/responses.py)) | `MockLLM` ([source](https://github.com/run-llama/llama_index/blob/main/llama-index-core/llama_index/core/llms/mock.py)), `MockEmbedding` ([source](https://github.com/run-llama/llama_index/blob/main/llama-index-core/llama_index/core/embeddings/mock_embed_model.py)) | Has a Postgres vector store integration, built around its own node model | Large |
| LangChain | `ChatOpenAI(use_responses_api=True)` ([source](https://github.com/langchain-ai/langchain/blob/master/libs/partners/openai/langchain_openai/chat_models/base.py)) | `FakeEmbeddings`, `DeterministicFakeEmbedding` ([source](https://github.com/langchain-ai/langchain/blob/master/libs/core/langchain_core/embeddings/fake.py)), `FakeListChatModel`, `GenericFakeChatModel` ([source](https://github.com/langchain-ai/langchain/blob/master/libs/core/langchain_core/language_models/fake_chat_models.py)) | `langchain-postgres`; `PGVector` deprecated in favour of `PGVectorStore` ([README](https://github.com/langchain-ai/langchain-postgres)) | Large; APIs move often |
| Haystack | Components are classes with `@component` and a `run()` returning a dict ([docs](https://docs.haystack.deepset.ai/docs/custom-components)); `OpenAIResponsesChatGenerator` ([source](https://github.com/deepset-ai/haystack/blob/main/haystack/components/generators/chat/openai_responses.py)) | Swap components in the pipeline graph | `pgvector-haystack` ([README](https://github.com/deepset-ai/haystack-core-integrations/tree/main/integrations/pgvector)) | Medium |

**Recommendation: plain Python + OpenAI SDK.** The pipeline has six stages, each one function behind a `Protocol`. A framework's own abstractions (nodes, documents, retrievers) would sit between our interfaces and the SDK without removing any code we must write: date extraction, the schema-constrained writer and the validator are all custom. The frameworks' fakes are good, but we would write the same fakes for our own interfaces anyway.

**When to switch:** if the pipeline grows agentic steps (tool use, multi-step research per profile) or needs many connectors (Requirement 11), Haystack's component model is the closest match to our interface-per-stage design.

## 3. Recommended end-to-end pipeline

> **Storage superseded by [ADR 0001](../docs/adr/0001-postgres-records-qdrant-vectors.md).** Read "pgvector" below as Qdrant, and the source tables as a Postgres server of their own. The stages are unchanged.

```mermaid
flowchart LR
    subgraph IDX["brief index"]
        direction TB
        L["SourceLoader<br/>JSON file"] --> C["Cleaner<br/>line heuristics"]
        C --> U[("upsert source row · relational<br/>by URL + content hash")]
        U --> EN["Enricher (LLM, Structured Outputs)<br/>date + evidence, region, is_article, summary"]
        EN --> CH["Chunker<br/>~800 tokens, by heading"]
        CH --> EM["Embedder<br/>text-embedding-3-small"]
    end
    subgraph GEN["brief generate --all"]
        direction TB
        P(["Profile + as_of"]) --> Q["one query per interest"]
        Q --> S["Store.search<br/>pgvector, WHERE date in window"]
        S --> F["RRF across interests<br/>group by source, region boost, quotas"]
        F --> R["LLM rerank top ~30<br/>keep ~10–12"]
        R --> W["Writer: GPT-5.6 luna<br/>JSON schema, source_ids enum"]
        W --> V["Validator + Markdown renderer"]
    end
    EM --> DB[("Vector store · Postgres + pgvector<br/>source, chunk + embeddings, run")]
    EN -->|LLM| OAI["OpenAI"]
    EM -->|embeddings| OAI
    DB --> S
    Q -->|embeddings| OAI
    R & W -->|LLM| OAI
    V -->|"Briefing + profile snapshot + run config"| BR[("briefing table · relational<br/>app Postgres")]

    class L,C,EN,CH,EM,Q,S,F,R,W,V pipe
    class U,BR store
    class DB vector
    class P trigger
    class OAI ext
    classDef pipe fill:#ede9fe,stroke:#6d28d9,color:#2e1065
    classDef store fill:#fef3c7,stroke:#b45309,color:#3b2005
    classDef vector fill:#ccfbf1,stroke:#0f766e,stroke-width:3px,color:#042f2e
    classDef trigger fill:#fce7f3,stroke:#be185d,color:#500724
    classDef ext fill:#e5e7eb,stroke:#4b5563,color:#111827
```

| Stage | Choice | Interface (fake used in tests) |
|---|---|---|
| Storage | Postgres `source`, `chunk`, `run` tables in the app database, upsert on normalised URL | `SourceStore` (in-memory) |
| Cleaning | Line heuristics; keep raw and cleaned text | `Cleaner` (pure function, no fake needed) |
| Dates | URL regex → LLM with evidence check; undated excluded from briefings | `DateExtractor` (rules) |
| Enrichment | One LLM call per source: date, region, is_article, summary; cached by content hash + prompt version | `LLM` (canned responses) |
| Chunks and vectors | ~800-token chunks, `text-embedding-3-small`, pgvector exact cosine search | `Embedder` (hash-based vectors), `VectorStore` (numpy) |
| Retrieval | Query per interest, RRF, group by source, soft region boost, quotas, LLM rerank, ~10–12 sources | pure functions over the fakes |
| Generation | Single Responses API call, Structured Outputs with a `source_ids` enum, Markdown rendered in code, validator | `LLM` (canned) |
| Framework | Plain Python + OpenAI SDK (superseded: LangChain inside our interfaces, [ADR 0007](../docs/adr/0007-langchain-inside-interfaces.md)) | — |
| Run log | Each run stores config, prompt hash, selected ids, usage, latency | `RunLog` (list) |

Estimated cost on this file: about $0.45 to index everything once, and about $0.02 per briefing including the rerank.

**What changes when the streaming worker arrives:**

- The scraper is a new `SourceLoader`. It writes `source` rows with `status = pending` through the same upsert. Unchanged content (same hash) is a no-op.
- `brief index` processes only `pending` rows, and embeds only chunks missing for the current `embedding_model`. It can then run on a timer or in a worker loop (B2 in [process-layout-options.md](process-layout-options.md)).
- Enrichment moves to the Batch API (50% cheaper, results within 24 hours, up to 50,000 requests per batch; [Batch guide](https://developers.openai.com/api/docs/guides/batch)) when volume grows and latency doesn't matter.
- `as_of` becomes the run date instead of the newest source date. Nothing else in `generate` changes.
- Past roughly 100k chunks (rough guess, not verified), add an HNSW index with iterative scans. Add a Parquet or warehouse export when analytics on the source history begin to load the app database.

## 4. Open questions

1. **`as_of`:** fix it to 6 May 2025, as the brief and filename say, or compute it as the newest extracted date (which a mis-dated source could push forward)?
2. **Undated sources:** exclude them from briefings (proposed), or include them marked "date unknown"?
3. **Duplicate URLs:** 5 URLs appear twice with different text. Keep the longer text, the later one, or both as separate versions?
4. **Schema ownership:** should the app's Alembic migrate the pipeline's `source` / `chunk` / `run` tables, or should the `rag` package own its own migrations?
5. **Non-OpenAI models:** is a local cross-encoder reranker acceptable, or should every model call be OpenAI (LLM rerank only)?
6. **Location:** soft boost (proposed), or should the London founder's briefing exclude US-only stories?
7. **Briefing size:** how many items or sources should a morning briefing hold? (Proposed: 10–12 sources, one section per interest that has news.)
8. **Embedding model:** start with `text-embedding-3-small` and test `-large` on the dashboard, or pick one now?
9. **Indexing speed vs cost:** run enrichment synchronously (minutes, ~$0.40) or through Batch (up to 24 hours, ~$0.20)? For a demo, synchronous seems right.

## 5. Sources

OpenAI:

- [GPT-5.6 luna model page](https://developers.openai.com/api/docs/models/gpt-5.6-luna)
- [Models overview](https://developers.openai.com/api/docs/models)
- [Using the latest model (GPT-5.6)](https://developers.openai.com/api/docs/guides/latest-model?model=gpt-5.6)
- [Pricing](https://developers.openai.com/api/docs/pricing)
- [Embeddings guide](https://developers.openai.com/api/docs/guides/embeddings)
- [Embeddings API reference](https://developers.openai.com/api/reference/resources/embeddings/methods/create)
- [Structured Outputs guide](https://developers.openai.com/api/docs/guides/structured-outputs)
- [Reasoning guide](https://developers.openai.com/api/docs/guides/reasoning)
- [Text generation guide](https://developers.openai.com/api/docs/guides/text)
- [Prompt caching guide](https://developers.openai.com/api/docs/guides/prompt-caching)
- [Batch API guide](https://developers.openai.com/api/docs/guides/batch)
- [Retrieval guide (vector stores, chunking defaults)](https://developers.openai.com/api/docs/guides/retrieval)

Databases and search:

- [pgvector README](https://github.com/pgvector/pgvector)
- [pgvector-python README](https://github.com/pgvector/pgvector-python)
- [full-stack-fastapi-template compose.yml](https://raw.githubusercontent.com/fastapi/full-stack-fastapi-template/master/compose.yml)
- [PostgreSQL: INSERT … ON CONFLICT](https://www.postgresql.org/docs/current/sql-insert.html)
- [PostgreSQL: text search tables and indexes](https://www.postgresql.org/docs/current/textsearch-tables.html)
- [PostgreSQL: text search controls and ranking](https://www.postgresql.org/docs/current/textsearch-controls.html)
- [SQLite FTS5](https://www.sqlite.org/fts5.html)
- [sqlite-vec README](https://github.com/asg017/sqlite-vec)
- [DuckDB vss extension](https://duckdb.org/docs/2.0/core_extensions/vss.html)
- [DuckDB full-text search extension](https://duckdb.org/docs/2.0/core_extensions/full_text_search.html)
- [DuckDB concurrency](https://duckdb.org/docs/2.0/connect/concurrency.html)
- [Chroma metadata filtering](https://docs.trychroma.com/docs/querying-collections/metadata-filtering)
- [LanceDB hybrid search](https://docs.lancedb.com/search/hybrid-search)
- [Qdrant hybrid queries](https://qdrant.tech/documentation/concepts/hybrid-queries/)
- [Qdrant Python client README](https://github.com/qdrant/qdrant-client)
- [FAISS: search parameters and IDSelector](https://github.com/facebookresearch/faiss/wiki/Setting-search-parameters-for-one-query)

Cleaning and dates:

- [trafilatura Python usage](https://trafilatura.readthedocs.io/en/latest/usage-python.html)
- [trafilatura README](https://github.com/adbar/trafilatura)
- [Mozilla Readability README](https://github.com/mozilla/readability)
- [htmldate documentation](https://htmldate.readthedocs.io/en/latest/)
- [htmldate core functions](https://htmldate.readthedocs.io/en/latest/corefunctions.html)
- [dateparser README](https://github.com/scrapinghub/dateparser)

Retrieval methods:

- [Gao et al., Precise Zero-Shot Dense Retrieval without Relevance Labels (HyDE), arXiv 2212.10496](https://arxiv.org/abs/2212.10496)
- [Cormack, Clarke and Büttcher, Reciprocal Rank Fusion outperforms Condorcet and individual Rank Learning Methods, SIGIR 2009](https://cormack.uwaterloo.ca/cormacksigir09-rrf.pdf)
- [Carbonell and Goldstein, The use of MMR, diversity-based reranking for reordering documents and producing summaries, SIGIR 1998](https://dl.acm.org/doi/10.1145/290941.291025) (DOI page returned 403 and the hosted PDF is a scan; citation only)
- [Sentence Transformers: cross-encoder applications](https://sbert.net/examples/cross_encoder/applications/README.html)

Frameworks:

- [LlamaIndex: custom LLM usage and Settings](https://developers.llamaindex.ai/python/framework/module_guides/models/llms/usage_custom/)
- [LlamaIndex `MockLLM` source](https://github.com/run-llama/llama_index/blob/main/llama-index-core/llama_index/core/llms/mock.py)
- [LlamaIndex `MockEmbedding` source](https://github.com/run-llama/llama_index/blob/main/llama-index-core/llama_index/core/embeddings/mock_embed_model.py)
- [LlamaIndex `OpenAIResponses` source](https://github.com/run-llama/llama_index/blob/main/llama-index-integrations/llms/llama-index-llms-openai/llama_index/llms/openai/responses.py)
- [LangChain fake embeddings source](https://github.com/langchain-ai/langchain/blob/master/libs/core/langchain_core/embeddings/fake.py)
- [LangChain fake chat models source](https://github.com/langchain-ai/langchain/blob/master/libs/core/langchain_core/language_models/fake_chat_models.py)
- [LangChain `ChatOpenAI` source](https://github.com/langchain-ai/langchain/blob/master/libs/partners/openai/langchain_openai/chat_models/base.py)
- [langchain-postgres README](https://github.com/langchain-ai/langchain-postgres)
- [Haystack custom components](https://docs.haystack.deepset.ai/docs/custom-components)
- [Haystack `OpenAIResponsesChatGenerator` source](https://github.com/deepset-ai/haystack/blob/main/haystack/components/generators/chat/openai_responses.py)
- [pgvector-haystack README](https://github.com/deepset-ai/haystack-core-integrations/tree/main/integrations/pgvector)
