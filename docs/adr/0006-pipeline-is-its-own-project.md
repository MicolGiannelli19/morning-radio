# 0006: The pipeline is its own project, and meets the app only in the App DB

**Status:** Accepted, 20 Nov 2026

**Renamed, 23 Nov 2026:** the `pipeline/` project and its `pipeline` package are now `rag/` and `rag`. "Pipeline" was the name of the project, the package and each ordered list of stages, so it now means only the last. The decision is unchanged: read `pipeline` below as `rag`.

## Context

The app and the pipeline do different jobs. The pipeline sorts the data: Index turns raw sources into records and vectors, and Generate turns a profile and the index into a briefing. The app serves the data: it reads stored briefings and edits profiles, in milliseconds. They run at different times, and they will need to scale differently: thousands of users mean many pipeline workers, while the API stays small.

Both used to live in one uv project in `backend/`, with the `brief` command inside the `app` package. That had three problems:

- **Shared dependencies.** The real pipeline brings the OpenAI SDK, the Qdrant client and Batch API code. In one project, the API image would install all of them without using any.
- **A blurred boundary.** `brief` sat inside `app`, so `app` imported the pipeline, and "the API never starts a pipeline run" could not be tested.
- **Shared code buried in Index.** The embedder, the stores and the Source records are used by Index and Generate both, but they lived under `index/`.

Options considered:

- **One project, with the pipeline as a second package** (as before, tidied up). Least setup, but the dependencies are still shared.
- **A uv workspace**: separate packages, one lockfile and one venv. Each package declares its own dependencies, but a forbidden import still works at runtime, and the versions still move together.
- **Two projects in one repo, each with its own venv.** The boundary is enforced by what is installed, and each side builds its own image.
- **Separate repos.** That suits separate teams or release cycles, and neither applies. A change to the contract between the two would need two coordinated pull requests instead of one commit.
- **The pipeline as a microservice the app calls.** Rejected in [process-layout-options.md](../../decisions/process-layout-options.md) (option C) and still rejected: nothing needs to call the pipeline. Index runs on a schedule, Generate runs for everyone ahead of time, and a future Regenerate button would put a job on a queue.

## Decision

- **Two uv projects in one repo,** each with its own venv, lockfile, tests and image:
  - `backend/`: the FastAPI app. It owns the App DB schema and its migrations.
  - `pipeline/`: the `pipeline` package (Index, Generate later, and what they share) and the `brief` command that runs it. It owns the Index DB and the vector store ([ADR 0001](0001-postgres-records-qdrant-vectors.md)).
- **They share no code.** They meet only in the App DB. Generate reads profiles, and `brief` writes briefings, citations and run records. Index never touches the App DB.
- **The App DB contract is the data format, and `backend` owns it.** While the App DB is files, the contract is the layout in [ADR 0005](0005-storage-behind-interfaces.md): `users.json`, `briefings/<user_id>/<YYYY-MM-DD>.md`, and `runs/` for run records. Once it is Postgres, the contract is the schema. `brief` only reads users and profiles, and only writes briefings, citations and runs.
- **Inside `pipeline/`:** the `pipeline` package never imports `brief`, and nothing imports FastAPI or `app` (`pipeline/tests/test_boundaries.py`). Code used by both pipelines sits at the top of the package (`models`, `stores`, `embed`), and each pipeline has its own subpackage (`index/`, then `generate/`).
- **The clock belongs to `brief`.** A pipeline takes its `as_of` date as an argument, and `brief` decides what today is.

## Consequences

- The API image installs only FastAPI and pydantic. Pipeline dependencies can change without touching it.
- Importing the app from the pipeline, or the reverse, fails, because the other side isn't installed.
- **The briefing format is written by one project and read by the other,** so it needs a contract test on both sides. It comes with the first code that writes briefings (Generate): one example of the App DB in a shared fixture folder. `pipeline` tests that what it writes matches the example, and `backend` tests that its stores read it. Until then nothing in `pipeline` writes to the App DB except run records, which `backend` doesn't read yet.
- Two of everything to run: `uv sync`, `pytest`, ruff and mypy, once in each project.
- **Next step, if needed: an internal API.** If the App DB schema starts changing often, or a second system needs the briefings, the app can expose internal endpoints for reading profiles and saving briefings, and become the only code that touches the App DB. That needs service-to-service auth and retries, so it waits for one of those triggers.
