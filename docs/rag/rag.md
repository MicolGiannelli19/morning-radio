# RAG pipeline

The `rag/` project: the Index and Generate pipelines, the `brief` command that runs them, and the `eval` command that scores their stages. It shares no code with the app and meets it only in the App DB ([ADR 0006](../adr/0006-pipeline-is-its-own-project.md)). The steps are walked through in [ingestion.md](ingestion.md) and [retrieval.md](retrieval.md), and step by step in one notebook per pipeline ([Index](../../rag/notebooks/index.ipynb), [Generate](../../rag/notebooks/generate.ipynb)).

## Layout

```
rag/
├── rag/            the library: takes inputs as arguments, returns results
│   ├── models.py   stores.py  embed.py  failures.py      shared by both pipelines
│   ├── postgres.py  qdrant.py  openai.py  migrations/    real implementations
│   ├── index/      the Index pipeline, its stages and checks/
│   └── generate/   the Generate pipeline: retrieve, write, render
├── brief/          the `brief` command: picks implementations, runs a pipeline, saves results
├── eval/           the `eval` command: runs one stage over a labelled set (sets/) and prints its scores
├── notebooks/      one walkthrough per pipeline, documentation only
└── tests/          mirrors the packages
```

## Rules

- **`rag` never imports `brief`, `eval`, FastAPI or the app**, and `generate/` never imports `index/`. Code both pipelines use sits at the top of the package. `tests/test_boundaries.py` checks the imports.
- **Only `brief` touches the App DB**, and only the commands (`brief`, `eval`) pick implementations.
- **Every component is a `Protocol` with an offline fake.** LangChain stays inside implementations ([ADR 0007](../adr/0007-langchain-inside-interfaces.md)), and only store implementations import a database client.
- **A component that can't finish a source raises `StageFailure`**: that source fails and the run carries on. An error no source can get past, such as a refused key, is `RunFatal` and stops the run.
- **A new `Source` field needs a migration.** Merged migrations are never edited: add the next number.
- **Source-specific code lives only in its connector.** The one exception is a one-off script under `eval/` that fetches the eval set's sample data before its connector exists, and is thrown away once it does: today `eval/fetch_sources.py`, until the Wikipedia connector (Epic 2). Nothing imports it.
- **A run asks the clock once**, in `brief`, and passes the as-of date in.
- **Notebooks change with the code.** A change to a step updates its pipeline's notebook in the same commit. Each step calls the real component, and the input is in the first cell, so it can be edited. `REAL_MODELS` in that cell picks OpenAI or the offline stand-ins: the tests run both notebooks with the stand-ins, and don't compare their outputs.

## Run

```bash
cd rag
uv run brief index --source ../sample-data/sources_06-05-25.json --as-of 2025-05-06
uv run brief generate --all --as-of 2025-05-06
```

With no settings, the stores are in memory and forget everything after the run. To keep the index, run `make stores` and `make migrate`, and set `INDEX_DATABASE_URL` and `QDRANT_URL` ([.env.example](../../.env.example)). With `OPENAI_API_KEY` set, enriching, embedding and writing are real and paid for. An index built without a key can't be searched with one, so start again with empty stores (`docker compose down --volumes`).

To score a stage, run `uv run python -m eval <name>`. An eval is an adapter, which runs the stage through its interface over the whole labelled set, plus metrics that each score the whole set, and LLM-judge metrics share one `Judge`. The result, with every output, is printed and not stored yet. It is returned as a value so a store can be added later. The cases every RAG eval is scored on are the eval interests in `eval/sets/interests.json`: sample profiles tagged by kind of edge case (ambiguous words, messy input, an empty window and so on), each with the meaning the listener intended. Their hand-picked Wikipedia sources are in `eval/sets/source-candidates.json`, and their text in `eval/sets/sources.json`, fetched once with `uv run python -m eval.fetch_sources`.

Open the notebooks in VS Code with `rag/.venv` as the kernel, or refresh their saved outputs with `uv run jupyter execute --inplace notebooks/*.ipynb`. With `REAL_MODELS = True` they need `OPENAI_API_KEY`, and each run is paid for.

## Testing

```bash
make stores               # Postgres and Qdrant, which some tests need
cd rag
uv run pytest             # with a 95% coverage floor
uv run pytest --no-cov    # without Docker: skips the real-store tests
```

- Each stage is tested through its `Protocol`. Every store, embedder and writer implementation runs one shared contract suite.
- Whole runs are tested over a small fixture file, with a component that breaks at every stage, and with a run cut off between the two stores.
- `fixtures/index/cases.json` holds one source per thing a source can be, each with its expected status and date.
- Real-store tests use databases and collections of their own, never the ones in `.env`.
