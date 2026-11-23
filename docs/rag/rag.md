# RAG pipeline

How the RAG project (`rag/`) is organised, the rules every change follows, and how it is tested. The RAG pipeline sorts the data, and the app serves it. The RAG pipeline is made of two pipelines, Index and (later) Generate. The app and the RAG pipeline are separate projects that share no code and meet only in the App DB ([ADR 0006](../adr/0006-pipeline-is-its-own-project.md)). A high-level walk-through of the steps is in [ingestion.md](ingestion.md) and [retrieval.md](retrieval.md), and [the notebooks](../../rag/notebooks/index/overview.ipynb) show each Index step in pictures. The stages and their reasoning are in [index-pipeline.md](../../decisions/index-pipeline.md) and [generate-pipeline.md](../../decisions/generate-pipeline.md). For the app, see [backend.md](../backend.md).

## Layout

```
rag/                          its own uv project, venv and image
├── rag/                      the library: inputs as arguments, results returned
│   ├── models.py             Source, Status and VectorRecord: what Index writes and Generate reads
│   ├── stores.py             SourceRecordStore and VectorStore, with in-memory versions
│   ├── failures.py           StageFailure: why a component could not finish a source
│   ├── window.py             window_start: the earliest day the window reaches back to
│   ├── embed.py              Embedder: Index embeds chunks, Generate its queries, with one model
│   └── index/                the Index pipeline
│       ├── pipeline.py       IndexPipeline: the stage order and each source's status
│       ├── models.py         RawSource, Run, RunCounts (Index only)
│       ├── retries.py        failed sources: when they are tried again, and the store that keeps them
│       ├── loaders.py  clean.py  dates.py  enrich.py  chunk.py  urls.py
│       └── checks/           source checks (ADR 0003) and their settings, checks.toml
├── brief/                    the `brief` command: picks components, runs a pipeline, saves results
│   ├── cli.py                `brief index` (and `brief generate` later)
│   ├── clock.py              what "today" is for a run: real, fixed, offset or the demo clock
│   └── config.py             Settings, from the env and the repo-root .env
├── notebooks/index/          one notebook per Index step, with pictures
│   ├── figures.py            draws the pictures
│   └── mock_data/            the made-up source files the notebooks read
├── tests/                    mirrors the packages; fixtures/ holds the fixture sources
└── pyproject.toml            dependencies (uv), ruff, mypy, pytest and coverage settings
```

`generate/` will sit next to `index/` and import from the top of the package, never from `index/`.

## Rules

- **The `rag` package never imports `brief`, FastAPI or the app.** It takes its inputs as arguments and returns results, so it can be tested without a database. `tests/test_boundaries.py` checks this. The app isn't installed in this venv, so importing it fails anyway.
- **Only `brief` touches the App DB,** and only through the App DB contract that `backend` owns: it reads users and profiles, and writes briefings, citations and runs. It never imports the app's code ([ADR 0006](../adr/0006-pipeline-is-its-own-project.md)).
- **Code used by both pipelines goes at the top of the package.** Code used by one pipeline goes in that pipeline's subpackage. Move a module up when a second pipeline needs it.
- **Every component sits behind a `Protocol`, with an offline fake** (embedder, LLM, stores, source loader, and every stage). `brief` is the only place that picks implementations (`stand_in_index_pipeline`).
- **LangChain stays inside implementations.** Its types never appear in a `Protocol` or `models.py`, LangSmith tracing is forced off, and LLM calls use `store=False` ([ADR 0007](../adr/0007-langchain-inside-interfaces.md)).
- **A component that can't finish raises `StageFailure`** (`failures.py`) with a reason from its list, never a provider's own exception. The pipeline turns any error into that source's failure and carries on, so nothing else catches errors.
- **A run asks the clock once.** `brief` gets the as-of date and passes it in, and no stage reads the system date.
- **One `Settings` object** (`brief/config.py`) reads the environment. Secrets such as `OPENAI_API_KEY` come only from the environment or the git-ignored `.env`.
- **Notebooks change with the code.** A change to a pipeline step updates its notebook in the same commit. `pytest` fails on stale outputs, but these are checked by hand:
  - the text, headings and links still describe the step
  - source files come from `mock_data/`, never from `tests/fixtures/` or the sample, so a notebook and a test can change without each other. Everything in it is made up
  - the **Today** notes and the stand-ins named in `overview.ipynb` match what is built: replacing a stand-in removes its note
  - the pictures still show what the step does (`figures.py`)
  - a new step or check hook has a notebook or section, and is listed in `overview.ipynb`, in `figures.py` (`STEPS`, `CHECKED`) and in [ingestion.md](ingestion.md)

## Run

```bash
cd rag
uv sync
uv run brief index --source ../sample-data/sources_06-05-25.json --as-of 2025-05-06
```

Run records go to `backend/data/runs/` (git-ignored), or under `APP_DATA_DIR` if it is set.

To see each step in pictures, start from [overview.ipynb](../../rag/notebooks/index/overview.ipynb). To refresh the saved outputs:

```bash
uv run jupyter execute --inplace notebooks/*/*.ipynb
```

## Testing

```bash
cd rag
uv run pytest                    # tests, plus the coverage floor (95%)
uv run ruff check . && uv run ruff format --check .
uv run mypy rag brief tests
```

| What | Where | How |
| --- | --- | --- |
| **Each stage** | `tests/index/test_*.py` | The stage's fake or simple implementation, through its `Protocol` |
| **Checks** | `tests/index/checks/` | Each check on its own, how results become a status, and a config that must match the checks |
| **Shared records** | `tests/test_models.py` | A status is written with its reason, and a check result says why unless it passed |
| **Failure reasons, and the window** | `tests/test_failures.py`, `tests/test_window.py` | Which reason an error is counted under, and where the window starts |
| **Retries** | `tests/index/test_retries.py` | When a failed source is tried again, when it is dead, and the contract of `FailedSourceStore` |
| **Failing sources** | `tests/index/test_failing_sources.py` | Whole runs with one component that breaks, at every stage: the rest of the run completes, and the source recovers, dies, is re-queued or expires |
| **Embedder** | `tests/test_embed.py` | The fake, through its `Protocol`: one unit-length vector per text, the same every time |
| **Store contract**: every implementation behaves the same | `tests/test_stores.py` | The same tests run against every implementation, through parametrised fixtures. A real store joins the params |
| **Fixture sources**: one per thing a source can be | `tests/index/test_cases.py` | Each source in `fixtures/index/cases.json` is cleaned as expected and ends with its status and date. What a stage that isn't built decides is a strict expected failure |
| **The whole sample** | `tests/index/test_sample.py` | Duplicate URLs, a second run, and the hardest PDFs. Skipped where `sample-data/` is missing, as in CI |
| **The whole Index run** | `tests/index/test_pipeline.py` | Every stage's stand-in over `tests/fixtures/index/sources_small.json`: counts, statuses, and running twice |
| **The command** | `tests/brief/test_cli.py` | `main()` with arguments: printed counts, the saved run record, and each clock option |
| **Notebooks** | `tests/test_notebooks.py` | Each notebook runs, and its saved values are current. Pixels aren't compared |
| **Boundaries** | `tests/test_boundaries.py` | The `rag` package never imports `brief`, and nothing imports the app or a web framework |

The rules for tests are the backend's ([backend.md](../backend.md#testing)): no network, files in `tmp_path`, nothing written to `backend/data`, and test names that state the behaviour.
