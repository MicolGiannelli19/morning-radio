# Testing

How morning-brief is tested, what exists today, and what still has to be added. The backend's commands and per-file test table are in [backend.md](backend.md#testing). This page covers the whole system: backend, frontend, the Index and Generate pipelines, and the quality of the briefings themselves.

## Principles

Every test in the repo follows these. Each has a reason, so break one only on purpose and write down why.

- **Every module is tested** ([code-structure.md](../code-structure.md)). `pytest` fails if backend coverage drops below 95%.
- **Tests run offline and give the same result every time.** No test calls the network or OpenAI. Time comes from a fixed `Clock`, the LLM is a fake that returns canned responses, files go in `tmp_path`, and nothing writes to `backend/data`. A test that needs a real service is opt-in (see [Test levels](#test-levels)).
- **Swappable means tested at the seam.** Every component that can be swapped (user and briefing stores, source record store, vector store, embedder, LLM, source loader, clock) has an interface, an offline fake, and **one contract suite that every implementation must pass**. A new implementation joins the fixture params and passes the same tests unchanged. This is how "it can be swapped" is shown, not just claimed ([ADR 0001](adr/0001-postgres-records-qdrant-vectors.md), [ADR 0005](adr/0005-storage-behind-interfaces.md)).
- **Test behaviour, not implementation.** Route tests go through HTTP. Test names state the behaviour in the terms of [CONTEXT.md](../CONTEXT.md) (`test_cannot_read_another_users_briefing`). Cleaning is judged by sentences that must survive and clutter that must not, never by an exact string match.
- **Tests keep the docs and contracts honest.** The generated data model, the OpenAPI schema and the frontend's profile limits are all checked by `pytest`, so they can't drift from the code without a red test.
- **Checks are pass/fail; quality is scored.** Rules a briefing must always meet (fresh, cited, the right length) are deterministic checks, tested like any other code. How *good* a briefing is (relevant, grounded) depends on an LLM, so it is scored by evals and tracked on the dashboard, not asserted in the unit suite.
- **Designed for scale, tested on small fixtures.** Tests use a handful of sources and two or three users. The behaviours that matter at scale are tested directly: a re-run gives the same result, one bad source never stops a run, a retry never makes a second briefing, listing never reads briefing bodies. Throughput (searches a second, rows a day) is measured by benchmarks, not unit tests.
- **Tests never depend on the sample file.** `sample-data/sources_06-05-25.json` is not committed. Sources a test needs are copied into `backend/tests/fixtures/`.

## Test levels

| Level | What it shows | When it runs | Status |
| --- | --- | --- | --- |
| **Unit** | One function or class does what it says | Every `pytest` / `npm test` | Built for the app; in progress for Index (MIC-31 branch) |
| **Contract** | Every implementation of an interface behaves the same | Every `pytest`, against the fakes and file stores | Built for `UserStore`, `BriefingStore`. Index stores on the MIC-31 branch, in-memory only |
| **API** | Status codes, auth, per-user scoping, validation, through HTTP | Every `pytest`, with in-memory stores | Built |
| **Architecture** | Boundaries hold: the pipeline never imports the app, every `/me` route is protected, operation ids are unique | Every `pytest` | Built (pipeline boundary on the MIC-31 branch) |
| **Docs freshness** | `docs/data-model.md` matches the models | Every `pytest` | Built |
| **Frontend** | Components and the app's flows, with the API mocked | Every `npm test` | Built |
| **Integration** | Real implementations (Postgres, Qdrant) pass the contract suites | Opt-in: `pytest -m integration`, and in CI with service containers | Not yet |
| **Live smoke** | Real OpenAI calls still match what the fakes assume | Opt-in, by hand: `pytest -m live`. Costs money, never on a PR | Not yet |
| **Briefing checks (G8)** | A briefing is fresh, cited and one page | Inside Generate before saving, in the testing skill, on the dashboard | Not yet |
| **Evals** | How relevant and grounded briefings are, per pipeline config | On demand and on a sample of daily runs; results on the dashboard | Not yet |
| **End-to-end** | Sign in, read and edit in a real browser against the real backend | Opt-in, before a release | Not yet |
| **Benchmarks** | The design target is reachable (1M users, 100k sources a day) | By hand, results written into the docs | One manual run (Postgres 18 storage test) |

The default `pytest` and `npm test` runs stay offline and fast (well under a second today). Anything slower or with a cost sits behind a marker or its own command.

## What exists today

```bash
cd backend && uv run pytest && uv run ruff check . && uv run mypy app tests scripts
cd frontend && npm test && npm run build      # build also type-checks
```

**Backend (on `main` and this branch):** 81 tests, 98% coverage. Routes, the store contract (memory and file), the OpenAPI contract, production wiring with the seed data, the seed data itself, settings, and data-model doc freshness. File-store safety is tested separately: unsafe ids are never opened, and writes are atomic. Details in [backend.md](backend.md#testing).

**Frontend:** 22 tests with Vitest and Testing Library. `api.ts` (headers, encoding, errors), the Markdown renderer (citations, links, **no raw HTML**, because briefings quote scraped pages), the profile page (trimming, de-duplication, the interest limit, failed saves) and the app's flows (sign-in, history, switching briefings without showing a stale one, sign-out, the backend being down). `test_openapi.py` checks that the frontend's profile limits match the API's.

**Index pipeline (MIC-31 branch, not merged):** about 65 tests over loaders, URLs, cleaning, dating, the clock, chunking, embedding, enrichment, the checks package, the models, the end-to-end `brief index` run with stand-ins, the CLI, the Index store contract (in-memory), and the boundary test that keeps FastAPI and the app out of the pipeline package. One small fixture file, `tests/fixtures/index/sources_small.json`.

## Still to add

Grouped by area. Each item says what it is, why, and what brings it in. Linear issues are linked where one exists.

### Across the repo

- **CI.** A GitHub Actions workflow that runs the commands above on every PR: `pytest`, ruff, mypy, `npm test`, `npm run build`. Quiet output (`-q`, no verbose logs, nothing that echoes secrets), because the repo is going public. This is the cheapest item on the list and protects everything else, so it comes first.
- **Test markers.** Register `integration` and `live` in `pyproject.toml`, and exclude them from the default run (`-m "not integration and not live"`), so plain `pytest` stays offline.
- **Integration job in CI.** Postgres and Qdrant as service containers, running `pytest -m integration`. Comes with the first real store.
- **Benchmarks as scripts.** The Postgres 18 storage test behind [data-model.md](data-model.md#briefing-storage) was run by hand. Turn it into a script, and add one for Qdrant filtered search (about 700 searches a second over about 15M chunks). Results are recorded in the docs, not asserted.

### Backend and App DB

- **Postgres stores join the contract suite.** `PostgresUserStore` and `PostgresBriefingStore` are added to the params in `tests/test_store.py` and must pass unchanged ([ADR 0005](adr/0005-storage-behind-interfaces.md)). Marked `integration`.
- **Migrations.** Alembic upgrades an empty database to head, and the models match the schema it produces.
- **Partitions and retention.** The nightly job creates the next 7 days of partitions and drops the day that left the window. An insert into a missing partition fails loudly. One briefing per user per day is enforced by the database ([data-model.md](data-model.md#one-briefing-per-user-per-day)).
- **Query shape.** Listing briefings and `/latest` never read the `markdown` column, and every history query filters `as_of` to the window so Postgres skips old partitions. Checked with `EXPLAIN` in an integration test, because this is what keeps the API fast at 1M users.
- **Paging, real auth, rate limiting, `GET /runs`.** Each gets route tests when it is built ([backend.md](backend.md#core-backend-decisions)). When real auth replaces the `X-User-Id` stub, the existing cross-user tests stay and run against the real dependency.

### Index pipeline ([MIC-30](https://linear.app/micla-taskflow/issue/MIC-30/epic-index-pipeline))

- **Merge the walking skeleton tests** (MIC-31).
- **Real stores pass the Index contract suite**: Postgres `SourceRecordStore` and Qdrant `VectorStore` (MIC-32).
- **The fixture set** from [index-pipeline.md](../decisions/index-pipeline.md#testing) (MIC-34): about 12 real sources covering a date in the URL, a date only in the text, no date, a very long page, a duplicate URL, a mostly-navigation page, a non-English page, a `javascript:` link and a listing page, plus synthetic ones for injection text, unsafe content and a blocklisted domain. Each records its expected status, date, date method, sentences that must survive cleaning and clutter that must not. The testing skill reuses them.
- **Each check tested on its own** against those fixtures (MIC-33). Moderation uses a fake in the unit suite (MIC-38).
- **Dating rules and the stale-on-arrival gate** (MIC-37): a source already outside the window is rejected before any paid step.
- **Failure isolation and recovery** (MIC-35): one bad source never stops a run, a re-run over the same input changes nothing, and retries end in one final status.
- **Nightly expiry and reconcile** (MIC-36): drift between Postgres and Qdrant is found and repaired.
- **Near-duplicate grouping** (MIC-42) and **Batch API enrichment with its deadline fallback** (MIC-43), driven by a fixed clock.
- **Run metrics** (MIC-39): the counts a run records add up to the sources it loaded.

### Generate pipeline (not started)

Built test-first with the fakes from G11: a fake embedder, the in-memory vector store, and an LLM that returns canned JSON. One test per core requirement in [generate-pipeline.md](../decisions/generate-pipeline.md#core-requirements):

- **G1:** retrieval never returns a source outside `window_start`..`as_of`, and the final check rejects one if it gets through.
- **G3:** an interest with no news is said to have none, rather than filled with weaker items.
- **G4:** every citation points to a source the writer was given. A made-up URL from the LLM fails the check.
- **G6:** a briefing over the length limit fails the check.
- **G10:** generation is keyed by user and `as_of`, so a retry never makes two briefings, and one failed user doesn't block the others.
- **G13:** an excluded source, or one in an excluded cluster, is never selected (MIC-24).
- **Prompt injection:** a source that contains instructions doesn't change what the writer is asked to do. Tested with a fixture here, and scored by evals with the real LLM.
- The boundary test is extended to the Generate package.

### Briefing checks and the testing skill (Requirements 8 and 9)

- **One checks module for briefings** (G8): valid Markdown, every item cited, every citation a real source inside the window, length within the limit. Unit-tested on good and bad briefings. Generate runs it before saving, the testing skill runs it against the API, and the dashboard shows its results. One module, so the three can't disagree.
- **The testing skill:** an Agent Skill that starts the app, runs the demo and runs the checks against the API's output. It reuses the Index fixtures. Not in Linear yet.

### Evals (Requirement 9)

- **Relevance and grounding scores** (Gen #21): a small hand-labelled set of sources for the two sample profiles, plus an LLM judge, run against each pipeline config. Scores are saved to the run and compared on the dashboard. At scale, a sample of each day's briefings is scored, not all of them.
- **Novelty across consecutive briefings** (MIC-28): two briefings in a row for the same user repeat no sources or stories.
- Evals are not part of the default test run, because they call the real LLM and their scores vary. A config change that drops a score below an agreed floor is flagged on the dashboard, not by a red test.

### Frontend

The frontend isn't judged, so these are lower priority.

- **A coverage report and floor** (`@vitest/coverage-v8`), to match the backend.
- **Generated API types.** `frontend/src/api.ts` is hand-written. Once the types are generated from `openapi.json`, a test fails when they are stale, the same way the data-model doc works. Today only the profile limits are cross-checked.
- **One browser smoke test** (Playwright): sign in, read today's briefing, open a past one, edit the profile, against the real backend and the seed data. Opt-in.
- **An accessibility check** (axe) on the main screens, since the UI claims WCAG AA contrast.

## Suggested order

1. CI, with the markers in place, so every later test runs on every PR.
2. Merge the MIC-31 tests, then the Index fixture set and checks (MIC-33, MIC-34).
3. The briefing checks module, before Generate writes its first real briefing.
4. Real stores and the integration job (MIC-32, then the App DB).
5. Generate's tests, written with each stage.
6. Evals and the testing skill, once Generate produces briefings worth scoring.
7. The frontend items.
