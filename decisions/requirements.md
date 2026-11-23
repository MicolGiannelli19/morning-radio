# Requirements

What the system has to do, in the order I plan to build it. Requirements 1–8 and 14 cover the brief. Requirement 9 (the evaluation dashboard) is my own addition, Requirements 10 and 11 are optional extensions, and 12 and 13 are stretch goals. How I arrived at this list is in [step-by-step-approach.md](step-by-step-approach.md) (Step 1). The detailed pipeline requirements are in [index-pipeline.md](index-pipeline.md) (I1–I14) and [generate-pipeline.md](generate-pipeline.md) (G1–G13). The document ends with my [assumptions](#assumptions), the [additional features](#additional-features) noted for later, and the [open questions sent to the team](#open-questions-sent-to-the-team).

Backend and UI come first as a walking skeleton: a FastAPI endpoint that returns a placeholder briefing, and a minimal UI that shows it. That gives an end-to-end app from day one, and each pipeline requirement after it replaces part of the placeholder with real output.

- **Requirement 1 (backend):** required, and it has to be FastAPI. Starts as a skeleton with a briefing endpoint per user that returns placeholder Markdown. *Status: skeleton built. What's built and what's missing is in [architecture.md](../docs/architecture.md#3-backend-fastapi) and [backend.md](../docs/backend.md#core-backend-decisions).*
- **Requirement 2 (UI):** required, though the brief says the frontend won't be judged. I'm keeping the UI minimal. I still want to show that I've thought about **which data each person is allowed to see**: a briefing is built from a person's profile (role, interests, location), so one user shouldn't be able to request or view another user's briefing. Rather than building full login, I'll scope the API per user so that access control can be added in one place later. *Status: skeleton built, and the profile (role, location, interests) can be edited on its own page (see [architecture.md](../docs/architecture.md#4-frontend)).*
- **Requirement 3 (ingestion and cleaning):** this is the core of the task. The sources file holds 273 already-scraped web pages, but the text is raw markdown full of navigation links and iframes, so it needs cleaning and parsing before anything else. Every source also passes a set of checks (invalid input, unsafe links, unsafe content, prompt injection, failed extraction) that live in one package and can be changed without touching the pipeline.
- **Requirement 4 (date extraction and filtering):** the sources have no published-date field, and only 39 of the 273 have a date in the URL. Dates are extracted by rules first (the URL, then the page text) and by the LLM only when the rules find nothing. Sources already older than the one-month window are rejected before any paid step, and Generate filters every briefing to the window. Sources whose date can't be found are excluded from briefings.
- **Requirement 5 (store):** source records in Postgres and their embeddings in a vector store (Qdrant), both behind interfaces so either can be swapped. Only the last month is kept. See [ADR 0001](../docs/adr/0001-postgres-records-qdrant-vectors.md).
- **Requirement 6 (relevance ranking per profile):** embed each profile's interests and location, then retrieve and rank sources against them (US health policy for Person 1, UK/London startup and AI news for Person 2).
- **Requirement 7 (briefing generation):** GPT-5.6 luna writes a Markdown briefing in which every claim is cited back to its source URL. This replaces the placeholder from Requirement 1.
- **Requirement 8 (testing skill):** an [Agent Skill](https://agentskills.io/home) that a coding agent can use to start the server and check the output: valid Markdown, citations present, no out-of-range sources.
- **Requirement 9 (evaluation dashboard):** a dashboard to observe and rank how the models and pipeline settings perform, so that choices like which embedding model or prompt to use are based on measurements rather than guesswork. Each briefing run is logged with its configuration (embedding model, prompt version, retrieval settings) and scored on:
  - **Freshness:** share of cited sources inside the 1-month window.
  - **Relevance:** how well the retrieved sources match the profile's interests (an LLM judge or a small hand-labelled set).
  - **Grounding:** share of claims backed by a cited source, and citations that point to real source URLs.
  - **Cost and latency:** tokens used and time per briefing.

  Runs are ranked side by side on these scores. The testing skill (Requirement 8) and the dashboard share the same checks: the skill runs them, and the dashboard shows the results over time.
- **Requirement 10 (web scraper) — optional:** it is unclear whether `sources_06-05-25.json` is an example of the input format or the complete dataset. If it's an example, the system would need to fetch more sources automatically for each person. Because the brief also says nothing may be more than 1 month older than 06/05/25, new scraping could pull in out-of-range content. I'm treating the scraper as optional, building against the provided file first and designing ingestion so that a scraper could plug in later. I've asked the team which they intended.
- **Requirement 11 (private user data) — optional:** extend the briefing beyond public sources with information unique to each user, such as their calendar (a briefing on today's meetings), saved reading or their company's internal documents. This would need explicit consent from each user, connectors per data source, and strict per-user isolation in the store and the API. The access scoping from Requirement 2 is designed with this in mind.
- **Requirement 12 (no repeats across briefings) — stretch goal, with hooks built now:** information a user has already seen in one briefing is not shown again in a later one. That covers the same source, and also the same story reported by another site. Users get briefings at their own cadence (daily, weekdays or weekly), and each briefing contains only what is new since their previous one. I missed this at first. With a 1-month freshness window and a daily briefing, the same top sources would come back every morning. The responsibility belongs to the per-user step of Generate, not to retrieval, because retrieval is shared between users with the same interest. Building the full feature can wait, since the single sample file only shows repeats if you generate twice. Three cheap hooks go in while Generate is built, so the later epic adds code without rewriting any: Generate takes its date window and an exclusion list as inputs, the merge step honours the exclusions, and citations are saved as rows. Details are in [generate-pipeline.md](generate-pipeline.md) (G13 and decisions 22–27).
- **Requirement 13 (see what was retrieved) — stretch goal:** a user can open a briefing and see the sources that retrieval found for them, not just the ones the briefing cites (citations are already required by the brief). For each interest, the view lists the candidates found, how they ranked, which ones were used, and why the rest were dropped (out of the date window, a near-duplicate, already seen, or below the cut). This builds trust, because the user can check that nothing important was missed, and it makes poor retrieval easy to spot. The data already exists: every run logs its candidates, scores and selections for the evaluation dashboard (Requirement 9, G12). So this adds one read-only endpoint, scoped to the current user like everything else (Requirement 2), and one panel in the UI.
- **Requirement 14 (delivery):** README with run instructions, standard Python (no notebooks), automated tests, private GitHub repo. Tests are written alongside each requirement; the README and repo are finalised last.

## Assumptions

- **Briefings are built from public information; personalisation comes from the profile.** All 273 sources are public and reached by URL (`source_type: "web_results"`, from 135 sites such as news outlets, gov.uk, cms.gov, fda.gov and EU institutions). Most are web pages, but 17 are documents, mostly PDFs such as GAO and CDC reports, bills and preprints, whose text the scraper has already extracted. The task provides no private data such as emails or calendars. The profile (role, interests, location) decides which public sources are selected and how they are framed. Pulling in private data is listed as an optional extension (Requirement 11).

- **The sample sources are not private.** I assume `sources_06-05-25.json` holds nothing confidential, so it is fine for it to be committed: every source in it is a public web address. The file is git-ignored now, but the first commits still contain it. The repo is private and may stay that way, but I plan as if it could become public, so secrets and user details are never committed.

- **Sources arrive as text. Index never opens a file.** Every source in the sample is a URL plus text the scraper already extracted to Markdown, and that is the only input supported. Extracting text belongs to the Collect pipeline. Any format works once its text is extracted, but the quality depends on that extraction. Not supported, because the sample has none of it:
  - Raw files: PDF, Word, PowerPoint, Excel, CSV or EPUB.
  - Audio and video, such as podcasts and YouTube, unless the page itself includes a transcript.
  - Feeds and other raw data, such as RSS, XML and JSON APIs.

  The sample does mention or contain these, but they are not used either:
  - Images and charts, which appear as links, or in a few pages as embedded image data. Text inside them is not read (no OCR), which also rules out scanned PDFs.
  - Files a page links to. 88 sources link to a PDF, and those PDFs are not fetched.

- **Users receive briefings repeatedly, and each one only covers what's new.** The brief describes a single briefing, but a product like this is read every morning (or every week). I assume each user has a cadence, and that a briefing never repeats a source, or a story, that the user was already sent (Requirement 12).

- **A user gets at most one briefing a day.** Every cadence (daily, weekdays or weekly) fits that, so one briefing per user per day is a rule the App DB enforces, not a limit users will hit. If regenerating is built later, it replaces the day's briefing rather than adding a second one, and the replaced briefing's citations go with it. Supporting several briefings a day would mean a version column in the unique rule ([data-model.md](../docs/data-model.md#one-briefing-per-user-per-day)).

- **The system is built for a large scale, not for the sample.** The design target is 1,000,000 users with about 5 interests each, retrieved per user, and 100,000 new sources a day kept for one month. Sizing is in [index-pipeline.md](index-pipeline.md).

- **Data older than one month is no longer relevant.** Briefings only use the last month, so both the source records and their embeddings are deleted once they fall outside the window.

- **Briefings and their citations are kept for one month too.** One window for everything keeps the job simple: a user's history shows about the last month of briefings, and the no-repeat check only looks back that far anyway (Gen #26). Briefings are stored in daily partitions, so each night the day that has left the window is dropped in one step instead of deleting millions of rows. One month plus a day is stored at any time, about 245 GB at the target. Keeping them longer is a product decision that needs no rework, only dropping days later ([data-model.md](../docs/data-model.md#briefing-storage)).

- **The demo runs on a shifted clock.** The sample's newest source is from 6 May 2025. Every run takes an `as_of` date, and for the demo the clock is moved back so that today lands on 6 May 2025. In production `as_of` is the real date in UTC.

- **Sources with no date are left out of briefings, for now.** One option is to treat the day a source was first seen as its date. That works for new pages in a live scraper stream, but is wrong for old pages found late, and with the sample it would make every undated page look like today's news. This needs a closer look (see [Additional features](#additional-features)).

## Additional features

Things noted while designing that are worth doing later, but are not built now. Each one fits behind an interface that already exists, so adding it doesn't mean rewriting what's there.

**Index pipeline**

- **Investigate undated sources.** Measure how often "first seen" is a wrong date before using it, and decide whether undated sources can appear in briefings marked "date unknown".
- **Remember expired URLs (stretch goal).** A slim `seen_url` table (URL hash, content hash, published date, final status, last seen) kept for 6 months, so a page that comes back after it expires isn't checked and enriched again.
- **Per-site cleaning rules.** Rules for sites that the generic cleaner handles badly, chosen by each domain's `extraction_failed` rate.
- **More source formats.** The Collect pipeline extracts text from the formats listed under [Assumptions](#assumptions) and delivers it through `SourceLoader`. Each record would also say what format it came from, because the sample's `source_type` is `web_results` for web pages and PDFs alike.
- **Long documents.** Only the first 15 chunks of a source are searchable, which suits news better than long reports. How much this loses on the sample is checked in MIC-45. A different rule for documents, such as a higher cap, comes after that.
- **Continuous batches.** Index runs once a day and uses the Batch API, with direct calls after a deadline. If news from the same day matters later, a worker can send batches every few hours instead.
- **Batch API for enrichment.** Already the production default (about half the cost of direct calls), so it's listed here only so the demo's use of direct calls isn't mistaken for the production setup.
- **Non-English sources.** They are kept, summarised in English, and their language is recorded. A config switch can reject them if briefing quality suffers.
- **URL reputation.** Google Web Risk checks every source URL, behind the checks package. It needs a paid key; without one the check records itself as skipped.
- **More vector stores.** pgvector (for small setups) and Pinecone implementations of `VectorStore`, each passing the shared contract tests.
- **Virus scanning.** Only needed once the Collect pipeline downloads files such as PDFs, and it belongs there, not in Index.

## Open questions sent to the team

- Is `sources_06-05-25.json` the full input for the briefing, or an example of the format, with the system expected to gather new sources for each person?
- How often do users expect a briefing (daily, weekdays, weekly, or their choice)? I've assumed users choose, with daily as the default.
