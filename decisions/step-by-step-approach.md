# Step-by-step approach

What I did, in order, and why. The detail is in the linked documents. I had never specifically built a RAG pipeline before this, and it has been an incredibly interesting experience.

## 1. Requirements

- Broke the brief into requirements in build order, plus my assumptions and the questions I sent to the team ([requirements.md](requirements.md)).
- Walking skeleton first: an API and UI with placeholder briefings. Each pipeline step then replaces part of the placeholder.
- Later added an evaluation dashboard and two stretch goals: no repeats across briefings, and letting users see what retrieval found for them.

## 2. Architecture, from high level to low level

- One page for the whole system: the Index pipeline, the Generate pipeline, the FastAPI backend, the frontend and storage ([architecture.md](../docs/architecture.md)).
- Then one design document per part, and a shared vocabulary for code and docs ([CONTEXT.md](../CONTEXT.md)).
- Sized for 1M users and 100k new sources a day, not for the 273-source sample.

## 3. Where the pipelines run

- Compared eight layouts, from running inside the API to a separate microservice ([process-layout-options.md](process-layout-options.md)).
- Chose the simplest: `brief index` and `brief generate` are commands, and the API only reads their results. Workers or a queue come later, as loops around the same functions.
- The pipeline never imports FastAPI or the app, so it is testable and every part can be swapped.
- Later, when the real components began to need their own dependencies, I made the RAG pipeline its own project, `rag/`, next to `backend/`. They share no code and meet only in the App DB. They are still not microservices: nothing calls the pipeline over the network ([ADR 0006](../docs/adr/0006-pipeline-is-its-own-project.md)).

## 4. Walking skeleton: backend and frontend

- FastAPI, cut down from full-stack-fastapi-template, plus React and Vite. It serves placeholder briefings, and the pipeline will replace them without changing the API.
- Every user route is under `/me`, with access control in one dependency and a stub login for now ([ADR 0004](../docs/adr/0004-per-user-api-under-me.md)). Users can edit their profile on its own page.
- Storage behind interfaces: files now, and Postgres later as one more implementation that passes the same contract tests ([ADR 0005](../docs/adr/0005-storage-behind-interfaces.md)). Briefing Markdown is treated as untrusted.
- The Pydantic models are the data model, and their reference is generated so it can't drift ([data-model.md](../docs/data-model.md)).
- Every module is tested, and `pytest` enforces coverage and keeps the docs current ([testing.md](../docs/ci-and-testing/testing.md)).
- Conventions and what's still missing: [backend.md](../docs/backend.md).

## 5. Data model for scale

- Designed the App DB that will replace the files, sized for 1M users. Not built yet ([data-model.md](../docs/data-model.md#app-db-schema-decided-not-built-yet)).
- Postgres 18 with SQLAlchemy 2.0 and Alembic. The row types stay inside the store module, so the API models don't change.
- Interests are shared rows, linked to each profile, so users with the same interest can later share retrieval and caching. When two interests count as the same is still open (MIC-47).
- One briefing per user per day, enforced by a unique rule, so re-running Generate replaces the day's briefing.
- Citations are rows that copy their source's URL, title and date. The no-repeat goal needs them (Requirement 12), and past briefings stay readable after their sources expire.
- Briefings are Markdown in Postgres, not S3: partitioned by day and kept for a month, so an expired day is dropped in one step. Tested on a local Postgres 18: about 8 GB a day at 1M users ([briefing-storage-options.md](briefing-storage-options.md)).

## 6. Index and Generate design

- Compared options for storage, search, cleaning, dating, retrieval and frameworks ([rag-pipeline-options.md](rag-pipeline-options.md)), then settled every Index decision ([index-pipeline.md](index-pipeline.md)).
- Checked which formats the sample contains: 256 web pages and 17 PDFs, all already extracted to text. Index supports text only, and the formats left out are listed as an assumption ([requirements.md](requirements.md#assumptions)). What the PDFs need (titles, dates, cleaning, long documents) is added to MIC-34, 37, 40 and 45.
- Three ADRs:
  - [0001](../docs/adr/0001-postgres-records-qdrant-vectors.md): Postgres for source records, Qdrant for vectors
  - [0002](../docs/adr/0002-source-identity.md): a source is identified by its normalised URL, and changes are found with a hash of its cleaned text
  - [0003](../docs/adr/0003-checks-package.md): checks live in their own package
- Free checks come before paid steps, every source goes through the LLM once (never once per user), and only the last month is kept.
- Wrote down the high-level steps of both halves before building the real pipeline: ingestion turns web pages into searchable records, once per source ([ingestion.md](../docs/rag/ingestion.md)), and retrieval turns one profile into a short list of sources ([retrieval.md](../docs/rag/retrieval.md)). Generate's open decisions: [generate-pipeline.md](generate-pipeline.md).

## 7. Index walking skeleton (MIC-31)

- `brief index` runs every stage end to end and offline, with a stand-in for each. Later issues swap them out one at a time.
- Built test-first at each interface, and reviewed against the standards and the spec before opening the PR.
- On the sample: 273 sources loaded, 268 indexed, and 5 skipped as duplicates.

## 8. CI and design review

- Every pull request runs `make check`: lint, types and tests ([ci.yml](../.github/workflows/ci.yml)).
- A Claude review then checks code changes against my own design rules, which linters can't judge ([design-review.md](../docs/ci-and-testing/design-review.md)). Why not a ready-made review app: [design-review-options.md](design-review-options.md).
- Challenge: CI couldn't find the review skill, and Claude improvised a review of the wrong diff. The action only trusts the base branch's copy, so the review is skipped until the skill is there.
- The rules live in the skill itself, not in a separate doc, so a PR can't loosen the rules that review it.

## 9. Source checks (MIC-33)

- Built before the real stores, not after: the Postgres schema saves each source's status and check results, so those had to exist first.
- Each check is one class and one entry in `checks.toml`, and adding one changes no pipeline code. A check with no entry is an error, so none is off by accident.
- Found two problems that only appear once sources can be rejected, and fixed both: a malformed URL crashed the run, and an oversized copy of a page could displace a good one.
- Web Risk is only an interface with a fake for now. With no key its check records itself as skipped. Before a real one is added, the check moves after the unchanged-page skip or caches its answers, so unchanged pages aren't paid for every run.
- Broke the code on purpose to check the tests. One change went unnoticed, because the code it broke was redundant, so I removed it.

## 10. Pipeline notebooks

- One notebook per Index step, each with pictures made by running the real code on made-up sources ([overview.ipynb](../rag/notebooks/index/overview.ipynb)). Stand-ins are labelled.
- Then each step got scenarios: a small source file in, through the real pipeline, what came out shown and asserted against what the run saved. They're cut-down copies of real sample sources wherever the sample has the case, so the notebooks show real pages, and made-up files are labelled as such.
- `pytest` runs them and compares the saved values, so they can't drift from the code. Pictures aren't compared, because their pixels differ between machines.
- For the demo, Enrich and Embed end with `live` cells that call the real models: three Enrich scenarios read by `gpt-5.6-luna`, next to what the file guessed, and the similarity picture redrawn with real embeddings. The tests leave them out, so they stay offline and free. The real LLM differed from the files three times, each time rightly: it wouldn't use a quote that wasn't in the text or a date in the future, and it called the made-up listing page, which holds a whole article, an article.
- Then Generate got the same: a notebook each for Retrieve, Write and Render, on ten cut-down sample sources and the task's two profiles, with an overview that writes both users' briefings. The offline stand-in's vectors are hashes, so the scenarios search with a made-up keyword embedder, and the `live` cells search with real embeddings and write with the real LLM. Render's scenarios are made-up drafts that break the rules (citing sources it wasn't given, links and Markdown in the text, a section for an interest the user doesn't have) to show what is dropped. The notebook helpers moved up a folder, as both pipelines use them.
- Updating the text and the stand-in labels with the code is a written rule ([rag.md](../docs/rag/rag.md#rules)), because a test can't check them. `rag/CLAUDE.md` points agents working in that folder to it.

## 11. LangChain (ADR 0007)

- First chose plain Python and the OpenAI SDK, then changed to LangChain while every stage it fills was still a stand-in, so nothing was rewritten ([ADR 0007](../docs/adr/0007-langchain-inside-interfaces.md)).
- Why: less splitting, prompt and structured-output code to maintain, easier provider swaps, and a library many engineers know.
- Used inside my interfaces, not instead of them, so every component stays swappable. It does chunking, embeddings and direct LLM calls.
- Not used for the Batch API (OpenAI SDK), writing to Qdrant (`qdrant-client`), or cleaning, dating, checks and citation checking (my own code). How Qdrant is searched was decided with the stores (MIC-32).
- Tested it against a fake OpenAI server before deciding the details:
  - The enricher and embedder would take bounded groups of sources, to run in parallel and use the Batch API. The enricher's part changed in step 18.
  - Privacy: LangSmith tracing will be forced off and LLM calls will use `store=False`, so profiles don't go to LangSmith and the Responses API doesn't store them.
  - Embedding tokens will be counted locally, because LangChain discards them.
  - Retries will be LangChain's within a run and mine across runs.
- No LangChain code yet: it starts with the enricher (MIC-40). Real model quality and cost aren't checked.

## 12. Cleaning and fixtures (MIC-34)

- Looked at every kind of line in the sample before writing a rule, then read what each rule dropped and kept.
- The cleaner keeps 70% of the sample's characters. `extraction_failed` rejects 3 of 273 pages: a menu, a company's "about" box and a paywall (MIC-48 took it to 2). Both numbers are checked by hand again in MIC-45.
- Cleaning must not cost dates: 218 sources have one near the top after cleaning, against 213 before, because the clutter above it is gone.
- Fixtures are short real excerpts, with one file of expected results. They found a bug straight away: "5. Mai 2025" looked like a list item. What MIC-37, 38 and 40 decide is a strict expected failure, so building those stages turns the tests on.
- Pages are untrusted, so I timed the patterns on hostile text. One took two minutes and is fixed.
- Broke the code on purpose in 40 places. The tests missed 8, so I added tests until they caught all 40.

## 13. Cleaning: what the rules were dropping (MIC-48)

- Reviewed my own PR and found the cleaner dropping real article text in three ways. Fixed them rather than carrying on, because a wrong hash is re-processed but lost text isn't.
- Wrote the rule down first: **when a line could be text or clutter, keep it.** Leftover clutter costs a few tokens; dropped text can't be found again. Every threshold is drawn on that side.
- Cookie and newsletter patterns dropped news about cookies ("Marketing cookies are being phased out, Google confirmed"). Narrowed each pattern by what a banner actually looks like, not by subject: its buttons and form end the line, a consent category says what it does on this site now, and the two patterns that read exactly like a report need a second condition.
- Took the 11 example lines from the review as tests first, then changed the patterns until all of them survived and the 15 banner lines still went.
- A page written in Windows-1252 but declared as something else lost its quotes and dashes to control characters, so prose looked garbled. Read those ten characters back. Kept the rest of the range as control characters: it is what the sample's garbled brochure is made of, so it still has to be dropped.
- Added short lines that are sentences of their own, and lists a colon leads into. A bare number isn't a sentence, so a line needs a word in it.
- The hostile-text test caught my own regression: walking back over a list to find its colon was quadratic and took 200 seconds. Each line's kind is now settled in one pass.
- Measured old against new on the sample: characters kept 69.8% → 69.9%, `extraction_failed` 3 → 2, 316 lines back and **none lost**. Read them by eye: mostly wrapped PDF text and footnotes, plus about 15 lines of UI chrome ("Loading...", "Apply now!") that MIC-45 can judge.
- Reviewed the result against the ticket again and found three of my own mistakes: "our" and "us" counted as a banner's voice, though news about a banner uses them too; a short "Menu:" was dropped but still rescued the menu under it; and the docs claimed bylines still go when one ending in a full stop now stays. Fixed the first two, corrected the third.

## 14. Real stores (MIC-32)

- `brief index` now keeps its index: source records in Postgres and vectors in Qdrant, both in Compose. Without them it still runs on the in-memory stores.
- One set of contract tests runs against every store, real and in-memory. Search (window, regions) was added to the interface for them.
- Writing the cut-off test first found a real problem: a changed page that was cut off between the stores still said `indexed`. Records now have no status until their vectors are in.
- Sources are untrusted, so the stores take any text: characters Postgres can't hold, and URLs too long for a normal index. The review found one way past this (a NUL in a URL stopped the run), now tested.
- Tests make their own database and collections, so they can't touch a real index. CI can't skip them.
- Broke the code on purpose in 38 places. The tests missed that Qdrant's search fields weren't indexed, so I added a test. One break still passes: it removes a shortcut that only saves a lock.

## 15. A new cleaner version (MIC-51)

- A new cleaner changes hashes, so a normal run would have paid to process pages that hadn't changed. Settled before the first paid stage (MIC-40): a page stored by another cleaner version is compared like with like, by cleaning its stored raw text again.
- Unchanged pages are skipped and keep their old `cleaner_version`, so a new cleaner is only applied by the backfill (MIC-44), as decision 23 says.
- Checked on the sample with the last real cleaner change (MIC-48): it changed the cleaned text of 94 of 268 pages, and now all 273 sources are skipped on the second run. Tested over every pair of stores, because it relies on the raw text coming back as it was saved.

## 16. Dating and the stale gate (MIC-37)

- Kept it simple so the whole pipeline comes first. I first built a fuller text rule (97 dates) and took it out again: the LLM reads what the rules leave undated.
- A text line counts only if a date is all it gives, and unlabelled lines that disagree cancel out, because some pages show today's date above their own.
- Result on the sample: 32 by URL, 59 by text, 182 left for the LLM (the 17 PDFs: 3, 3 and 11). Read all 59 by eye: 5 are doubtful.
- The skeleton's URL rule got one wrong: `/2025/04/04-02-2025-...` is 2 April, not 4 April.
- A month with no day is not a date. It costs a few PDFs, and keeps every window filter simple (decision 15).
- The stale gate is a check, as ADR 0003 asks, so it needed a fourth hook (`after_date`) and the as-of date passed to the checks. It rejects 27 sources before they are paid for.
- Two of MIC-34's expected failures turned into passes by themselves, which is what they were for.

## 17. The simplest Generate, for a demo

- Built the thinnest real version of Generate before the rest of Index, so the service runs end to end: `make demo` indexes the sample, writes both briefings and opens the app.
- One search per interest inside the window, merged with RRF into at most 12 sources, then one `gpt-5.6-luna` call that returns JSON. My own code turns it into Markdown.
- Left out: reranking, keyword search, the location boost, caching, citation rows, Generate's run record and the check before saving (G8).
- The writer has read untrusted pages, so the renderer trusts nothing: an item citing a source it wasn't given is dropped. Rendering hostile drafts through the frontend's own Markdown parser found two ways to make a link (HTML entities and email addresses), both fixed.
- Tests run offline, with the OpenAI embedder and writer against a made-up server. One example of the App DB is tested from both projects, as ADR 0006 asks.
- A failed user is logged without the error's message, which may quote their profile.
- Not run against OpenAI yet, so the minimum similarity (0.3) and the prompt are untested guesses.
- Cut the README to what a reviewer needs in five minutes: add a key, run it, see it. The reference moved to `docs/development.md`.

## 18. Enrichment, the smallest useful part (MIC-40)

- One `gpt-5.6-luna` call per source gives a summary, whether it is an article, suspected injection, and a date where the rules found none. Regions, topics, language, titles and token counts are left for later.
- The LLM's date is not trusted: its quote must be in the text. The pipeline decides that, so every enricher is held to it.
- Kept the interface at one source, and called it from 8 threads. Taking groups can wait for the Batch API.
- A source whose call fails is not saved and the run carries on, so retries (MIC-35) can be added later.
- Undated sources are still indexed and never searched.
- Not run against OpenAI yet, so the prompt and the 20,000-character cap are untested guesses.

## 19. First real run

- Ran `make demo` with the key: 191 of 273 sources indexed in about 150 seconds, 90 of them usable, and two clearly different briefings.
- With Claude Code, followed the data through each step in Postgres and Qdrant, and checked both briefings. Added how to do this to the README.
- Reading the output found what the tests couldn't: stray source numbers, briefings over length and a wrong date. Wrote these down with everything else I know is missing ([known-gaps.md](known-gaps.md)), and went through every requirement to say whether it was met ([requirements-status.md](requirements-status.md)).

## 20. A second day in the demo

- The sample is one day's scrape, so I split it once: one source in five is held back as day 2, with five day-1 pages repeated and five edited. `make demo-index SOURCE=... AS_OF=2025-05-07` indexes it into the same stores and writes that day's briefings. The source and date are always passed in, so any later scrape is indexed the same way. A split command in the pipeline was over-engineering, so the days are committed files instead.
- It shows the index growing from a stream instead of being built once: new pages are added, unchanged ones skipped, changed ones indexed again, and `first_seen_at` says which day each arrived.
- In production the same step reads a day's files from a bucket or a staging table through another `SourceLoader`. Not built yet.
- Grilled the next step with Claude Code: 51 real pages from about 7 May 2025, from business, tech, health, football and research sources (the first try, general news, was mostly politics and was replaced), made once into a file in the sample's format and indexed as day 3 with the same `make demo-index`. No scraper in the repo yet. All the source files are committed, so the demo runs from a clone ([fresh-sources-plan.md](fresh-sources-plan.md)).

## 21. Run and step logs

- While running the demo I couldn't tell where a run was. Added INFO logs: each run's start and end, progress per batch, and each step's counts in and out and time.
- Counts and times only, never a profile or any text. Logs aren't saved or structured yet, and there are no metrics or alerts.
- The first version logged a line per batch of 8, so a real day would print thousands. It now logs about every 10%, puts the step counts in one aligned table, and drops the log level and most of the run id from each line.

## 22. A briefing for a typed profile

- For the demo I wanted to try a profile live without adding a user. `brief generate --position ... --interest ... --location ...` (or `make demo-brief`) prints that briefing and saves nothing.
- It reuses the same Generate pipeline as `--all` and `--user`, so what's shown is what a user with that profile would get.

## 23. Failures, retries and dead sources (MIC-35)

- An error in any stage fails one source and the run goes on. It is tried again after 1 and then 2 more days, and is `dead` after three attempts. `brief index --retry-dead` gives it the attempts back.
- Changed the design half-way. The first version put the failure on the Source record and relied on the loader giving the page again. That works for a file, but not for a daily feed, where it would never come back. Failed sources now have a store of their own that keeps the version that failed, and each run ends with the ones that are due.
- Keeping them apart from the Source records also means a failure doesn't change the status of what is indexed.
- Broke one component at a time, at every stage, to check that the rest of the run completes. That found a URL with half a Unicode character and a source that isn't an object, which each stopped the run.
- Reviewing it found problems the first tests didn't: a dead page wasn't taken out when its link became unsafe, an empty copy of a page ended the retries of a good one, and an attempt that broke while saving left vectors that nothing repaired. Each has a test now.
- Merged after the real stores and enrichment: failed sources got their own Postgres table. A refused OpenAI key now stops the run, rather than failing every source in turn and using up their attempts.

## Next

- The rest of enrichment. Then grouping, the checks after Clean and Enrich, and the nightly jobs.
- The rest of Generate, the App DB and the evaluation dashboard.
