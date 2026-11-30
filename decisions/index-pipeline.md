# Index pipeline: requirements and decisions

The Index pipeline turns raw web sources into records and vectors that the [Generate pipeline](generate-pipeline.md) can search. It runs once a day as `brief index`, and it never runs as part of a user's briefing.

Every decision that used to be open here was settled in a design session on 18 Nov 2026. The options behind them, with sources, are in [rag-pipeline-options.md](rag-pipeline-options.md). Where the pipelines run is covered in [process-layout-options.md](process-layout-options.md). The decisions that are hard to undo have ADRs in [docs/adr/](../docs/adr/).

## Where it sits

| # | Pipeline | Command | Status |
|---|---|---|---|
| 3 | Collect: scrape the web into sources | a background worker | Optional, later |
| **1** | **Index: check, clean, date, enrich, chunk, embed, group, store** | `brief index`, once a day | **This document** |
| 2 | Generate: one profile + the index → a Briefing | `brief generate` | [generate-pipeline.md](generate-pipeline.md) |

## Size: design for scale, not for the sample

`sources_06-05-25.json` shows what raw sources look like, not how many there will be. The sample is for tests and the demo. The design target is:

- **100,000 new sources a day**, kept for **one month**. That is about 3M live sources and about 15M live chunks (more if pages run long).
- **1,000,000 users with about 5 interests each.** Retrieval runs per user (see [Generate](generate-pipeline.md)), so the store must answer about 5M filtered vector searches a day, most of them in an early-morning window. That is roughly 700 searches a second at peak.
- About **$160 a day** for the LLM read of every source with direct calls, about half that through the Batch API, and about $10 a day for embeddings.

Data older than the one-month window is no longer relevant to any briefing, so it is deleted, not archived.

## Input and output

**Input:** web sources in the format of `sources_06-05-25.json`, which is `{"reference_by_id": {uuid: {source_type, url, title, description, text}}}`. For now the input is that file. Later it is the Collect pipeline, coming in through the same `SourceLoader` interface. The loader contract has two optional fields that the file leaves empty: `published_at` (a date the scraper read from the page's HTML metadata) and `fetched_at`.

What the sample shows about the raw text:

- `text` is raw scraped Markdown full of navigation links and iframes. A simple line filter keeps about 60% of the tokens.
- Some pages are longer than the embedding model's limit of 8,192 tokens (56 of 273).
- The same URL can appear more than once with different text (5 of 273). In the sample these are the same article scraped twice with different amounts of page clutter, not real revisions.
- Not every source is a web page. 17 of 273 are documents, mostly PDFs (GAO, CDC and CMS reports, bills, an EU regulation proposal, arXiv and medRxiv preprints), found by the URL alone, so a few more may be hidden behind URLs that don't say so. Their `text` is already extracted to Markdown, with headings, image links and some LaTeX, so Index treats them as text like any other source. They are about five times longer (median 68K characters against 14K for web pages), and about 9 of the 17 run past the 15-chunk cap (decision 14), so only their first part is indexed (estimate, at about 4 characters a token).
- Those 17 documents differ from web pages in other ways too:
  - Their title is just the URL and their description is empty. No other source has its URL as the title (one web page has a blank title). This finds documents better than the file extension, which finds only 14 of the 17.
  - Only 3 of the 17 have a full date in the URL. Some near the top of the text name only a month ("April 2025").
  - Some have lines wrapped mid-sentence, so a very short line can be real text.
  - One (the ELTI brochure) is partly garbled by its extraction: at least 95 of its 1,449 lines contain control characters. Most of the rest reads normally.
- There is no published-date field. Some sources have a year and month in the URL (39 of 273, by the research's count), and many more have a full date near the top of the text (142 of 273), though not always the published date (decision 15).

**Output:**

- One **Source** row per web page in the index database (Postgres): normalised URL, title, raw and cleaned text, content hash, published date and how it was found, regions, topics, language, summary, `cluster_id`, `is_primary`, status, check results and the versions that produced it.
- Several **Chunk** vectors per Source in the vector store (Qdrant), plus one title-and-summary vector per Source. Each vector carries the fields searches filter on: `source_id`, `published_at`, `regions`, `language`, `cluster_id`, `is_primary`, `embedding_model`.
- A **Run** record for each run: config, counts, tokens, cost and time. The CLI saves it to the app database, where the dashboard reads it, and to the index database, next to the sources it produced.

The stores must answer three kinds of query: "chunks most similar to this text, published inside this window, optionally in these regions", "sources published between these dates" and "this source by id or URL".

## Core requirements

- **I1 Load.** Sources come in through a `SourceLoader` interface. The JSON file is the first implementation, and the Collect pipeline becomes another.
- **I2 Clean.** Remove navigation, link lists, iframes and other page clutter so that mostly the article body is left. Keep the raw text as well, so cleaning can be re-run and audited.
- **I3 Date.** Give every Source the date it was published and record how it was found (loader, URL, text or LLM). A source with no date is marked undated and never given a guessed date.
- **I4 Chunk and embed.** Split cleaned text into chunks that fit the embedding model and embed them with an OpenAI embedding model. Every chunk points back to its Source.
- **I5 Queryable at scale.** Similarity search with a date and region filter stays fast at the design target: about 15M live chunks and about 700 searches a second at peak.
- **I6 Incremental and repeatable.** Running the same source through again changes nothing and costs nothing. Only new or changed sources are processed.
- **I7 Once per source.** All work that doesn't depend on the user (checking, cleaning, dating, summarising, tagging, embedding, grouping) happens here, once per source. Generate never repeats it for each user.
- **I8 Near-duplicates.** The same story published on many sites is detected and grouped, so it can't fill a briefing on its own.
- **I9 One bad source doesn't stop the run.** A source that fails is marked with a reason, and temporary failures are retried in later runs.
- **I10 Swappable and tested offline.** Each component has the real implementation and a test fake. Cleaning, dating and the checks are tested against a set of real and synthetic sources with expected results.
- **I11 Logged.** Each run records its config (models, versions) and its counts: loaded, skipped, rejected and flagged by reason and by domain, dated by each method, failed, dead, chunks, tokens, cost and time. The evaluation dashboard reads these.
- **I12 Cost per source.** Well under one cent per source, including the LLM read. The research estimates about $0.0016.
- **I13 Checked.** Every source passes a set of checks for invalid input, unsafe links, unsafe content, prompt injection and failed extraction. The checks live in one place and can be changed without touching the pipeline.
- **I14 Bounded.** Nothing older than the one-month window is kept, in either store.

## Decisions

### When it runs and what "now" means

1. **Index runs once a day**, not as a worker that indexes each source as it arrives. Sources only need to be ready for the next morning's briefings. A continuous worker is listed under Additional features in [requirements.md](requirements.md).
2. **Every run takes an `as_of` date from a `Clock`.** In production the clock is the real date in UTC: the service is global, so the date must not depend on the timezone of the machine that runs it. For the demo, an offset clock moves today back so that it lands on 6 May 2025, the sample's newest date, and the demo's date still moves forward one day per real day. Tests use a fixed clock. Generate uses the same `as_of`.

### Storage ([ADR 0001](../docs/adr/0001-postgres-records-qdrant-vectors.md))

3. **Two stores.** Postgres holds the Source records, statuses and check results. Qdrant holds the vectors and the fields searches filter on.
    - `source` is partitioned by published week. Each partition is made when a source first needs it, so no job has to run ahead of time. Undated sources have a partition of their own, which takes nothing else.
    - `first_seen_at` is the as-of date of the run that first loaded the page, not the real date, so that expiry works on the demo's clock too. A newer copy of the page doesn't change it.
    - A published date can be null, so the id alone can't be unique across partitions. The store locks the id while it saves.
    - All vectors share one collection, and a search always names its embedding model, so vectors of two models are never compared during a backfill.
4. **A separate Postgres server for the index**, not the app's. It is one more Compose service and a second connection string. Index and app records can't be joined, so a `briefing_citation` stores the source id and URL as plain values.
5. **The `rag` package owns its migrations.** It never imports the app's models. They are numbered SQL files, applied by `brief index migrate`. Alembic, which the App DB will use, would add SQLAlchemy to write the same SQL by hand: it can't generate partitions.
6. **Postgres is the source of truth.** Writes to Qdrant are idempotent upserts keyed by chunk id, and a source is marked `indexed` only after the upsert succeeds. A nightly reconcile job repairs any drift between the two.
    - Before the vectors change, the record is saved with no status. Without that, a changed page that was cut off half-way would still say `indexed`, with vectors that don't match its record. If the page then changed back, it would be skipped as unchanged and never repaired.
7. **Expiry.** A nightly job deletes vectors with `published_at < as_of − 1 month` from Qdrant and drops the matching weekly partitions in Postgres.
8. **Swappable.** Both stores sit behind interfaces (`VectorStore`, `SourceRecordStore`). One set of contract tests runs against every implementation: the in-memory fake, Qdrant, and any later one (pgvector, Pinecone). Adding a store means writing one class and passing those tests.

### Identity and duplicates ([ADR 0002](../docs/adr/0002-source-identity.md))

9. **A Source is identified by its normalised URL**: lowercase host, no tracking parameters, no `#fragment`, no trailing slash.
10. **Changes are detected with a hash of the cleaned text.** A re-scrape that only changes page clutter has the same hash, so it is skipped at no cost.
    - Hashes are only compared when the same `cleaner_version` made them. When a stored source was cleaned by another version, its stored raw text is cleaned again with the current cleaner, and the new hash is compared with that. The extra cleaning costs no money, and ends once a backfill has applied the new version.
11. **Latest wins.** When a URL comes back with a different hash (made by the same cleaner, decision 10), the new version replaces the old one and is processed again. The old hash is logged. When both versions arrive in the same run, the one with the longer cleaned text wins, among those that passed the load checks.
12. **Near-duplicates are grouped by story.** Each source gets one extra embedding of its title and summary. A source with cosine similarity ≥ 0.90 to a source from the last 7 days joins that source's `cluster_id`. Every source is kept, and the earliest in each cluster is marked `is_primary`. Generate cites the primary and can list the others as "also reported by". The threshold is tuned on the sample.

### Cleaning and chunking

13. **Cleaning v1 is generic line rules**: drop link-only lines, iframes, image-only lines, cookie and newsletter text, garbled lines, and very short lines (under 20 letters). Every row records its `cleaner_version`. A hook for per-site rules exists, but per-site rules themselves are a later improvement, driven by the `extraction_failed` rate per domain.
    - **When a line could be text or clutter, it stays.** Leftover clutter costs a few tokens; text that was dropped can't be found again. Every rule below is drawn on that side, and MIC-45 goes through what is kept and dropped by hand.
    - A short line stays if it is a heading or a table row, holds a date (decision 15 reads dates from the cleaned text), is part of wrapped text, is a list item next to a longer one, is a sentence of its own ("He resigned."), or is in a list that a line ending in a colon leads into. A bare number is not a sentence, so a line has to have a word in it, and only a line that is kept can promise a list ("Menu:" doesn't save the menu under it). A byline or dateline still goes, unless it ends in a full stop ("Forbes Staff.") and so reads as a sentence: MIC-45 looks at those.
    - A line is garbled if at least 2% of it is control characters. In the sample the least garbled line has 2.5%. Below that they are strays: they are removed and the line stays.
    - A page written in Windows-1252 but declared as Latin-1 or UTF-8 loses its quotes and dashes to that range, which made a line of prose look garbled and deleted a dash inside a longer one (`2020–2025` became `20202025`). Those ten characters are read back as Windows-1252 before the share is counted. The rest of the range stays a control character, because it is what the sample's garbled brochure is made of (… Œ ƒ).
    - Cookie and newsletter patterns are English only, and match what a banner or form says, so news about cookies stays. A pattern that reads the same as a report needs a second condition: a banner's buttons or form end the line (`BANNER_TAIL`), a consent category describes what it does on this site in the present ("are used to", not "are being phased out"), "we use cookies" is a short sentence (`BANNER_SENTENCE`) or speaks to the reader ("you", "your"), and "by continuing ..." asks the reader to agree. Only the reader's words count, because news about a banner says "our" and "us" too. The thresholds are MIC-45's to tune.
    - Pages are untrusted, so every pattern must take time in proportion to the text. One early pattern took two minutes on a hostile 200K-character page, and a later walk back over a list did the same, so each line's kind is settled in one pass over the page.
14. **Chunks are about 800 tokens**, split on headings and paragraphs, with about 10% overlap and the source title at the start of each chunk. At most 15 chunks per source, because in news what matters is near the top, and the cap limits the cost of very long pages. The splitting itself uses LangChain's text splitters.

### Dates

15. **Rules first, the LLM last.** The date comes from the first of: the loader's `published_at`, the URL, a regex near the top of the text, and only if all of these fail, the LLM. The LLM must quote the text it found the date in, and its date is accepted only if that quote appears in the source. Dates in the future are rejected: a rule that finds only one finds nothing, and the next rule tries.
    - **Text rule:** a line in the first 1,500 characters of the cleaned text that is only a full date, with or without its label and weekday, in English. A date labelled as published wins. Without a label, every such line has to give the same date, because where they differ one is today's date or another page's. Any other layout goes to the LLM.
    - **A month is not a published date.** "April 2025" has no day, and a day is never made up (no first of the month, no mid-month). The source goes on undated, and unless the LLM finds a full date it ends as `rejected:undated`. Storing the month with its precision was the alternative: every window filter, in Qdrant and in Generate, would then have to handle two kinds of date for a few documents. The GAO report that names only a month (`gao-25-107377.pdf`) also has its product page in the sample, with the full date.
    - **In the sample** (273 sources, as of 6 May 2025): 32 dated by URL, 59 by text and 182 by neither. Of the 17 PDFs, 3 by URL, 3 by text and 11 by neither. The research counted 39 URLs with a year and month, some with no day, and 142 texts with any full date near the top, including events and lists. Read by hand, 54 of the 59 text dates are the page's own. The other 5 are two update dates (cleaning dropped one's label), two home pages and a hearing.
16. **Stale on arrival.** A source dated by rules as older than `as_of − 1 month` is rejected before any paid step (27 of the sample's 266 that reach dating). Generate's window filter is what keeps briefings fresh; this gate only avoids paying for sources no briefing can use. The first day of the window is the same day of the month before, or its last day if it is shorter (31 March → 28 February), and it is not stale.
17. **Undated sources are excluded.** They keep their Source row, with status `rejected:undated`, and are not embedded. How to handle them better (for example by treating first-seen as the date) is listed under Additional features.

### Enrichment

18. **One structured LLM call per source** (`gpt-5.6-luna`), only for sources that passed every earlier check. It returns: a 2–3 sentence summary in English, regions, topics, `is_article`, `language`, `suspected_injection`, and a date with its quote when the rules found none. Direct calls use LangChain's `ChatOpenAI` with `store=False`, so the Responses API doesn't store them. The enricher takes one source, and the pipeline calls it for a few at once (8). It is sent at most the first 20,000 characters.
    - **A call that fails after the client's retries** ends the source as `failed:enrichment_failed`. Nothing is saved, so the next run tries it again.
    - **Not built yet:** regions, topics, language and titles. The first two stay empty, and the language is always `en`.
19. **Regions are ISO 3166 country codes plus `EU` and `GLOBAL`**, and a source can have several. A profile's location is mapped to the same codes (London → `GB`).
20. **Non-English sources are kept.** The summary is written in English, and the language is recorded. A config switch can reject them if quality suffers.
21. **Batch API with a deadline.** Enrichment is submitted to the Batch API as early as possible, and anything not back by a configured deadline (for example 04:00) is sent as direct calls, so the morning briefings never wait. The demo and development use direct calls. Both sit behind the `Enricher` interface. Batch uses the OpenAI SDK, since LangChain doesn't wrap the Batch API, and needs separate submit and collect steps.

### Embeddings

22. **`text-embedding-3-small` at 1,536 dimensions.** Every vector records which model made it. Comparing it with `-large` (shortened to 1,536 dimensions) is a dashboard experiment. Calls go through LangChain's `OpenAIEmbeddings`, for a group of sources at a time. It discards token usage, so tokens are counted locally.
23. **Re-indexing.** A changed content hash re-processes that source automatically. A new cleaner version, enrichment prompt version or embedding model is never applied automatically to a source that hasn't changed. It is applied by an explicit backfill command over the live window, which is bounded by the one-month window. Each row records `cleaner_version`, `enrich_prompt_version` and `embedding_model`, so a backfill knows which rows are out of date.
    - A new cleaner changes the hashes of pages that haven't changed. Decision 10 stops that from re-processing them: an unchanged page is skipped and its row is left as it is, old `cleaner_version` included, until the backfill. The same goes for rejected rows: a page the old cleaner left too little of stays `extraction_failed`. Which rejected rows the backfill covers is settled with it (MIC-44).

### Checks and statuses ([ADR 0003](../docs/adr/0003-checks-package.md))

24. **Checks are their own package.** Each check declares its name, the hook it runs at (`on_load`, `after_clean`, `after_date` or `after_enrich`), its cost tier, and its result (`pass`, `reject:<reason>`, `flag:<reason>`, `fail:<reason>`, or `skip:<reason>` when it can't run). Thresholds, the domain blocklist and which checks are on live in one config file. The pipeline only calls `checks.run(hook, source, as_of)` at four fixed points, so adding or changing a check never touches pipeline code.
25. **Every source ends a run with exactly one status:**

| Status | Meaning | What happens |
|---|---|---|
| `indexed` | Passed every check | Searchable |
| `skipped` | Same URL and same content hash as before (decision 10) | Nothing, at no cost |
| `rejected:<reason>` | A permanent problem with the content | Never retried. Counted per reason and per domain |
| `flagged:<reason>` | Indexed, but held back from briefings | Kept for review. Never shown to users. Its vectors are marked `flagged`, and searches leave them out |
| `failed:<reason>` | A temporary error: timeout, rate limit, server error, malformed LLM output | Retried in later runs with growing delays |
| `dead` | Failed 3 times | Shown on the dashboard. `brief index --retry-dead` re-queues it after a fix |

- **What fails.** An error in any stage fails that source and nothing else, and so does a check that can't answer. An implementation says why by raising `StageFailure` with a reason from a fixed list, so no provider's exception types reach the pipeline. Any other error is counted as `unexpected_error` and logged with its traceback, because it is probably a bug. An error that isn't about one source still stops the run, such as a loader that can't read its file.
- **Retries are part of each run,** after the sources the loader gave, not a separate job. The loader gives a run only what is new, so a failed source is kept, text included, and tried again whether or not it is loaded again.
- **Failed sources have a store of their own,** `FailedSourceStore`, apart from the Source records. A failure decides nothing about the page, so the record keeps the status of the version that is indexed, while a newer version waits. A dead page can therefore still be found in its older version.
- **An attempt that breaks while saving** can leave vectors that don't match the record. The next attempt repairs that: after a failure, a page is never skipped as unchanged. Until then, or if the source dies, it is left to reconcile (decision 6).
- **Delays.** The second attempt waits 1 day and the third waits 2 more, measured in as-of dates. Until then nothing after cleaning runs for the source, and repeating a run on one day can't use up its attempts. The load checks still run whenever the page is loaded, as for any source.
- **Newer versions.** A newer version of a waiting or dead page replaces the one kept, because the latest wins (decision 11), but doesn't end the wait. A load check that rejects the page takes effect at once, even if the page is dead: its link may now be unsafe.
- **Several copies in one run.** If none is usable, one that failed stands for the page before one that was rejected, so an empty copy can't end the retries of a good one.
- **Expiry.** A failed or dead source is removed a month after the version kept was loaded, at the start of a run. Its published date isn't known, because dating may not have run. Trying it again doesn't start the month again, and a newer version does.

26. **The checks.** The reason for a rejection or a flag is the check's name, unless the table gives another:

| Check | Hook | Result |
|---|---|---|
| `invalid_input`: no URL or no text | `on_load` | reject |
| `unsafe_url`: a scheme other than `http`/`https`, or a blocklisted domain | `on_load` | reject |
| `too_large`: raw text over the size limit | `on_load` | reject |
| `url_reputation` (paid): a URL Google Web Risk lists as dangerous | `on_load` | reject as `unsafe_url`. If Web Risk can't answer, fail as `url_reputation_unavailable` |
| `extraction_failed`: fewer than 300 letters and digits left outside headings after cleaning (paywall stubs, menus, cookie walls, 404 pages) | `after_clean` | reject |
| Moderation (`omni-moderation-latest`, free): categories news never needs, such as sexual content involving minors | `after_clean` | reject |
| Moderation: categories news legitimately covers, such as violence or self-harm statistics | `after_clean` | flag |
| `stale_on_arrival`: dated by rules as older than `as_of − 1 month` | `after_date` | reject |
| `not_article`: listing and index pages | `after_enrich` | reject |
| `stale_llm_date`: dated by the LLM as older than `as_of − 1 month` | `after_enrich` | reject as `stale_on_arrival` |
| `undated`: no date from any method. Not built yet: these are indexed, and searches leave them out | `after_enrich` | reject |
| `suspected_injection`: the page contains instructions aimed at an LLM | `after_enrich` | flag |

Links inside the cleaned text that use any scheme other than `http`/`https` (the sample has `javascript:` links) are replaced by their text during cleaning. Moderation scores are stored so thresholds can be tuned on the dashboard. Web Risk needs a paid key (the free Safe Browsing Lookup API is for non-commercial use only). With no key configured, the check records itself as skipped instead of failing. Before a real Web Risk client is added, `url_reputation` must move after the unchanged-page skip or cache its answers: at `on_load` it runs on every source in every run, so unchanged pages would be paid for each time. Virus scanning is not needed here, because Index only handles text it never runs or opens. It belongs to the Collect pipeline once that downloads files such as PDFs.

27. **Source text is always treated as data.** It is wrapped in delimiters, the LLM returns structured output, and the briefing writer can only cite from a fixed list of ids (Gen #16). This is the main defence against prompt injection; the `suspected_injection` flag is the second.
28. **Each rejection reason has an owner.** If one domain's `extraction_failed` rate suddenly rises, the site has probably changed its layout, which means a per-site cleaner rule. If the `dead` count or any rejection rate moves well away from its usual level, the dashboard alerts.

### Framework ([ADR 0007](../docs/adr/0007-langchain-inside-interfaces.md))

29. **LangChain is used inside implementations only**, never in a `Protocol` or `models.py`, so every component stays swappable. LangSmith tracing is forced off.

## Stage order

The free checks come first, then the cheap ones, then the paid steps.

```
1. Load            SourceLoader → normalise URL
   checks.on_load  invalid_input · unsafe_url (scheme, blocklist) · too_large · url_reputation (Web Risk)
2. Clean           line rules → cleaned_text → content hash
                   same URL + same hash → skipped (no cost)
                   (stored by another cleaner version: its raw text is cleaned again to compare)
   checks.after_clean  extraction_failed · moderation (reject or flag)
3. Date by rules   loader hint → URL → text regex
   checks.after_date   stale_on_arrival (dated and older than as_of − 1 month)
4. Enrich (LLM)    Batch, then direct after the deadline: summary · regions · topics · is_article ·
                   language · suspected_injection · date + quote (only if step 3 found none)
                   quote not found in the text → treated as undated
   checks.after_enrich not_article · flag:injection · stale (LLM date) · rejected:undated
5. Chunk + embed   ~800-token chunks (max 15) + one title+summary embedding per source
6. Group           near-duplicates → cluster_id, is_primary
7. Store           save the record with no status → upsert into Qdrant → mark the source indexed in Postgres

Separate nightly jobs: expiry (as_of − 1 month), reconcile Postgres ↔ Qdrant
Each run ends with the failed sources that are due. They go through the same steps
```

## Testing

- Every component has an offline fake, and every module has tests.
- **Fixtures** live in `tests/fixtures/index/cases.json`. Short excerpts of real sources cover: a date in the URL, a date only in the text, no date, a duplicate URL, a page that is mostly navigation, a `javascript:` link, a listing page, a PDF with wrapped lines, a partly garbled PDF, and PDFs with only a month, with a date outside the window, and with a date range in the title. Made-up fixtures cover what the sample can't show: a page that isn't in English (the sample has none), injection text, unsafe content and a blocklisted domain. The very long page is made up too, to keep the file small.
- **The whole sample** is checked by tests that run only where the file is (duplicate URLs, a second run that skips everything, how many sources each rule dates, the hardest PDFs).
- Each fixture records its expected status, its date and date method, a few sentences that must survive cleaning, and a few clutter lines that must not. Cleaning is judged by those, not by an exact string match.
- The testing skill (Requirement 8) reuses the same fixtures.

## Build order

The work is tracked in Linear under [MIC-30 Epic: Index pipeline](https://linear.app/micla-taskflow/issue/MIC-30/epic-index-pipeline) (child issues MIC-31 to MIC-45). The walking skeleton comes first: `brief index` runs end to end over the sample with in-memory fakes. Then the real stores and the checks package. After those, cleaning, dating, enrichment, moderation, retries and the nightly jobs can be built in parallel, and each issue leaves `brief index` running and tested.

## Later

These are listed in the Additional features section of [requirements.md](requirements.md), not built now:

- A `seen_url` table that remembers expired URLs for 6 months, so a page that comes back after it expires isn't processed again (stretch goal).
- A better rule for undated sources.
- Per-site cleaning rules.
- A continuous worker that sends batches every few hours.
- pgvector and Pinecone implementations of `VectorStore`.
- More source formats, and a chunk rule for long documents.

## Out of scope for now

- The Collect pipeline (scraping) itself, including virus scanning of downloaded files.
- Opening files: extracting text from PDFs, Office files, audio, video or images, and fetching files that pages link to. Index takes text only. What isn't supported is listed in [requirements.md](requirements.md#assumptions).
- Exporting to a warehouse or Parquet files for analytics.
