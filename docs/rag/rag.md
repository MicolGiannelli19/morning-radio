# RAG pipeline

How the RAG project (`rag/`) is organised, the rules every change follows, and how it is tested. The RAG pipeline sorts the data, and the app serves it. The RAG pipeline is made of two pipelines, Index and Generate. The app and the RAG pipeline are separate projects that share no code and meet only in the App DB ([ADR 0006](../adr/0006-pipeline-is-its-own-project.md)). A high-level walk-through of the steps is in [ingestion.md](ingestion.md) and [retrieval.md](retrieval.md), and the notebooks show each step in pictures, for [Index](../../rag/notebooks/index/overview.ipynb) and for [Generate](../../rag/notebooks/generate/overview.ipynb). The stages and their reasoning are in [index-pipeline.md](../../decisions/index-pipeline.md) and [generate-pipeline.md](../../decisions/generate-pipeline.md). For the app, see [backend.md](../backend.md).

## Layout

```
rag/                          its own uv project, venv and image
├── rag/                      the library: inputs as arguments, results returned
│   ├── models.py             Source, Status, VectorRecord, SearchHit: what Index writes and Generate reads
│   ├── stores.py             SourceRecordStore and VectorStore, with in-memory versions
│   ├── failures.py           StageFailure: why a component could not finish a source; RunFatal stops the run
│   ├── postgres.py           PostgresSourceRecordStore, and applying the migrations
│   ├── migrations/           the Index DB's schema, as numbered SQL files
│   ├── qdrant.py             QdrantVectorStore
│   ├── embed.py              Embedder: Index embeds chunks, Generate its queries, with one model
│   ├── openai.py             OpenAIEmbedder, and a refused key as RunFatal
│   ├── generate/             the Generate pipeline
│   │   ├── pipeline.py       GeneratePipeline: retrieve, write, render, for one user
│   │   ├── models.py         Profile, RetrievedSource, Draft, Briefing (Generate only)
│   │   └── retrieve.py  write.py  render.py    Retriever, Writer and Renderer
│   └── index/                the Index pipeline
│       ├── pipeline.py       IndexPipeline: the stage order and each source's status
│       ├── models.py         RawSource, Run, RunCounts (Index only)
│       ├── runs.py           RunStore: in memory and in Postgres
│       ├── retries.py        failed sources: when they are tried again, and the stores that keep them
│       ├── progress.py       each step's counts and time, and when progress is due, for the run's logs
│       ├── loaders.py  clean.py  dates.py  enrich.py  chunk.py  urls.py  window.py
│       └── checks/           source checks (ADR 0003) and their settings, checks.toml
├── brief/                    the `brief` command: picks components, runs a pipeline, saves results
│   ├── cli.py                `brief index`, `brief index --retry-dead`, `brief index migrate` and `brief generate`
│   ├── app_db.py             reads profiles and saves briefings, in the files `backend` reads
│   ├── clock.py              what "today" is for a run: real, fixed, offset or the demo clock
│   ├── logs.py               how progress is shown on stderr: the time, then the message
│   └── config.py             Settings, from the env and the repo-root .env
├── notebooks/                one notebook per step, with pictures
│   ├── figures.py            draws the pictures
│   ├── show.py               shows a scenario's input and output as Markdown
│   ├── live.py               the real models, for the cells tagged `live` (paid)
│   ├── index/                Index's notebooks, and the source files they read in mock_data/
│   └── generate/             Generate's, with scenarios.py, the index and profiles they share
├── tests/                    mirrors the packages; fixtures/ holds the fixture sources
└── pyproject.toml            dependencies (uv), ruff, mypy, pytest and coverage settings
```

`generate/` imports from the top of the package, never from `index/`.

## Rules

- **The `rag` package never imports `brief`, FastAPI or the app.** It takes its inputs as arguments and returns results, so it can be tested without a database. `tests/test_boundaries.py` checks this. The app isn't installed in this venv, so importing it fails anyway.
- **Only `brief` touches the App DB,** and only through the App DB contract that `backend` owns: it reads users and profiles, and writes briefings, citations and runs. It never imports the app's code ([ADR 0006](../adr/0006-pipeline-is-its-own-project.md)).
- **Code used by both pipelines goes at the top of the package.** Code used by one pipeline goes in that pipeline's subpackage. Move a module up when a second pipeline needs it.
- **Every component sits behind a `Protocol`, with an offline fake** (embedder, LLM, stores, source loader, and every stage). `brief` is the only place that picks implementations (`stand_in_index_pipeline`, `generate_pipeline`).
- **LangChain stays inside implementations.** Its types never appear in a `Protocol` or `models.py`, LangSmith tracing is forced off, and LLM calls use `store=False` ([ADR 0007](../adr/0007-langchain-inside-interfaces.md)).
- **A component that can't finish a source raises `StageFailure`** (`failures.py`) with a reason from its list, never a provider's own exception. The pipeline turns any error about one source into that source's failure and carries on, so a component catches an error only to say what it means. An error no source could get past (a refused API key) is `RunFatal` instead, and stops the run.
- **Only the store implementations import a database client** (`psycopg`, `qdrant_client`). `tests/test_boundaries.py` checks this.
- **A new field of `Source` needs a migration.** Each field has the column of the same name, so a field with no column fails the contract tests. A migration that has been merged is never edited: add the next number. They are plain SQL, applied in order and all together.
- **A run asks the clock once.** `brief` gets the as-of date and passes it in, and no stage reads the system date.
- **One `Settings` object** (`brief/config.py`) reads the environment. The tests read their own variables, in `tests/conftest.py`. Secrets such as `OPENAI_API_KEY` come only from the environment or the git-ignored `.env`.
- **Notebooks change with the code.** A change to a pipeline step updates its notebook in the same commit. `pytest` fails on stale outputs, but these are checked by hand:
  - the text, headings and links still describe the step
  - source files come from the notebook's own `mock_data/`, never read from `tests/fixtures/` or `sample-data/`, so a notebook, a test and the sample can change without each other. A scenario is a cut-down copy of a real source from the sample, under its own `ref_id`, wherever the sample has the case. A case the sample lacks is made up, and its section says so
  - the **Today** notes and the stand-ins named in `overview.ipynb` match what is built: replacing a stand-in removes its note
  - a cell that calls a real model, for the demo, is tagged `live`, gets its model from `notebooks/live.py`, and shows `live.NO_KEY` without a key. `pytest` leaves `live` cells out, so the tests stay offline and free, and their saved outputs are from the last run with a key
  - the pictures still show what the step does (`figures.py`)
  - a new step or check hook has a notebook or section, and is listed in its pipeline's `overview.ipynb`, in `figures.py` (`STEPS`, `CHECKED` or `GENERATE_STEPS`) and in [ingestion.md](ingestion.md) or [retrieval.md](retrieval.md)
  - the Generate notebooks search with `WordCountEmbedder`, made up for them in `scenarios.py`, because the offline stand-in's vectors carry no meaning. Its word lists are only for the scenarios: a new scenario may need a word added

## Run

```bash
cd rag
uv sync
uv run brief index --source ../sample-data/sources_06-05-25.json --as-of 2025-05-06
```

Run records go to `backend/data/runs/` (git-ignored), or under `APP_DATA_DIR` if it is set.

With no settings, `brief` uses in-memory stores that forget everything after the run. To keep the index, start Postgres and Qdrant ([compose.yml](../../compose.yml)), set `INDEX_DATABASE_URL` and `QDRANT_URL` as in [.env.example](../../.env.example), and create the tables and the collection:

```bash
make stores    # needs Docker
make migrate   # `brief index migrate`: safe to repeat
```

A collection holds vectors of one length. If the embedding model changes to another, set `QDRANT_COLLECTION` to a new name and migrate again.

Then write briefings from the index, for every user or for one:

```bash
uv run brief generate --all --as-of 2025-05-06
uv run brief generate --user policy-analyst --as-of 2025-05-06
```

They go to `briefings/` in `APP_DATA_DIR`, and replace any for the same day. A user whose briefing fails is logged and counted, and the others are still written.

**With `OPENAI_API_KEY` set, these are paid for:** `brief index` enriches and embeds with OpenAI, if it is using the real stores, and `brief generate` embeds its queries and writes with it. Without a key both use offline stand-ins. An index made without a key can't be searched with one, and `brief index` skips its unchanged sources, so start again with an empty database and a new collection. The same goes for sources indexed before the real enricher: they keep the stand-in's summary. For the stores in Compose, `docker compose down --volumes` empties both. The least similarity an interest needs is set per embedding model (`OPENAI_MIN_SCORE` in `brief/cli.py`).

To see each step in pictures, start from [Index's overview](../../rag/notebooks/index/overview.ipynb) or [Generate's](../../rag/notebooks/generate/overview.ipynb). To refresh the saved outputs:

```bash
uv run jupyter execute --inplace notebooks/*/*.ipynb
```

With `OPENAI_API_KEY` set, this also runs the `live` cells at the end of Index's `4_enrich.ipynb` and `5b_embed.ipynb` and of Generate's `overview.ipynb`, `1_retrieve.ipynb` and `2_write.ipynb`, which call the real models and are paid for (a few cents in all). Without it, those cells save `live.NO_KEY` over their last real outputs, so refresh them with the key, or leave them out of the commit.

## Testing

```bash
make stores                      # Postgres and Qdrant, which some tests need
cd rag
uv run pytest                    # tests, plus the coverage floor (95%)
uv run pytest --no-cov           # without Docker: skips the tests of the real stores
uv run ruff check . && uv run ruff format --check .
uv run mypy rag brief tests
```

| What | Where | How |
| --- | --- | --- |
| **Each stage** | `tests/index/test_*.py` | The stage's fake or simple implementation, through its `Protocol` |
| **Checks** | `tests/index/checks/` | Each check on its own, how results become a status, and a config that must match the checks |
| **Shared records** | `tests/test_models.py` | A status is written with its reason, and a check result says why unless it passed |
| **Failure reasons** | `tests/test_failures.py` | Which reason an error is counted under |
| **Retries** | `tests/index/test_retries.py` | When a failed source is tried again, when it is dead, and the contract of `FailedSourceStore`, in memory and in Postgres |
| **Failing sources** | `tests/index/test_failing_sources.py` | Whole runs with one component that breaks, at every stage: the rest of the run completes, and the source recovers, dies, is re-queued or expires. A refused key stops the run |
| **Enricher contract** | `tests/index/test_enrich.py` | The fake, and the OpenAI one against a made-up server: a date only when one is needed, and safe to call from several threads. Which of its dates count is tested on its own |
| **Embedder contract** | `tests/test_embed.py` | The fake, and the OpenAI one against a made-up server: one unit-length vector per text, the same every time |
| **Each Generate step** | `tests/generate/` | Retrieval never selects a source that is excluded or outside the window, the writers share a contract (the OpenAI one against a made-up server), and the Markdown never holds an unknown citation or a made-up link |
| **App DB contract** | `tests/brief/test_app_db.py`, `tests/generate/test_render.py` | What `brief` reads and writes matches `fixtures/app-db/`, which `backend` tests that it reads |
| **Store contract**: every implementation behaves the same | `tests/test_stores.py`, `tests/index/test_runs.py` | The same tests run against the in-memory, Postgres and Qdrant stores, through the fixtures in `tests/conftest.py`. A new store joins their params |
| **Index DB schema** | `tests/test_postgres.py` | Migrations apply once, all or nothing, and sources are filed by published week |
| **A run that is cut off** | `tests/index/test_interrupted.py` | Over every pair of stores: whatever was cut off isn't indexed, and the next run settles it |
| **Fixture sources**: one per thing a source can be | `tests/index/test_cases.py` | Each source in `fixtures/index/cases.json` is cleaned as expected and ends with its status and date. What a stage that isn't built decides is a strict expected failure |
| **The whole sample** | `tests/index/test_sample.py` | Duplicate URLs, a second run, how many sources each rule dates, and the hardest PDFs. Skipped where `sample-data/` is missing |
| **The whole Index run** | `tests/index/test_pipeline.py` | Every stage's stand-in over `tests/fixtures/index/sources_small.json`: counts, statuses, running twice, and running again with a new cleaner version |
| **A new cleaner version** | `tests/index/test_new_cleaner.py` | Over every pair of stores: an unchanged page is left as it was, and a changed one is processed |
| **The command** | `tests/brief/test_cli.py`, `tests/brief/test_generate.py` | `main()` with arguments: printed counts, the saved run record and briefings, each clock option, `--retry-dead`, a refused key, one user failing, which components a key picks, tracing off, and runs against the real stores |
| **Notebooks** | `tests/test_notebooks.py` | Each notebook runs, and its saved values are current. Pixels aren't compared |
| **Boundaries** | `tests/test_boundaries.py` | The `rag` package never imports `brief`, nothing imports the app or a web framework, only the store implementations import a database client, and only the implementations that use LangChain import it |

The tests of the real stores make a database and collections of their own and remove them, so they are safe to run next to a real index. They never touch the database and the collection that `.env` names. `REQUIRE_STORES=1` makes a missing store an error instead of a skip, as `make test` and CI do.

The rules for tests are the backend's ([backend.md](../backend.md#testing)): no network beyond the stores on this machine, files in `tmp_path`, nothing written to `backend/data`, and test names that state the behaviour.
