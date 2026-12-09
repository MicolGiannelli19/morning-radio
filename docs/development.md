# Development

Commands, settings and fixes for working on the project. To run the demo, see the [README](../README.md).

## Commands

`make help` lists them all. The main ones:

| Command | What it does |
| --- | --- |
| `make install` | Install every project's dependencies |
| `make dev` | Backend and frontend on placeholder briefings, no Docker or key needed. API docs at http://127.0.0.1:8000/docs |
| `make demo`, `make demo-clean` | Index day 1, write the briefings and run the app (paid). Delete the demo |
| `make demo-brief PROFILE='...'` | Print one briefing for a profile you type, saving nothing (paid) |
| `make stores`, `make migrate` | Start the index's Postgres and Qdrant, and create their tables |
| `cd rag && uv run python -m eval <name>` | Run one eval and print its scores and outputs. `-h` lists the evals |
| `make test`, `make check` | Tests, or lint, type-check and tests (what CI runs). Need Docker, no key |

Ports: `BACKEND_PORT`, `FRONTEND_PORT`, `INDEX_DB_PORT` and `QDRANT_PORT` override the defaults, for example `make dev BACKEND_PORT=8011`.

## Settings

Copy [.env.example](../.env.example) to `.env` in the repo root, one `KEY=value` per line. It is git-ignored.

| Setting | What it does |
| --- | --- |
| `OPENAI_API_KEY` | Enrich, embed and write for real (paid). Without it, offline stand-ins |
| `INDEX_DATABASE_URL`, `QDRANT_URL` | The index's stores. Set both, or neither for in-memory stores |
| `QDRANT_API_KEY`, `QDRANT_COLLECTION` | For a Qdrant that needs a key, and which collection (default `index`) |
| `DATA_DIR`, `APP_DATA_DIR` | Where the backend and `brief` keep profiles and briefings (default `backend/data`) |

## Logs

`brief` logs progress to stderr: each step's counts and time, and the run's start and end. Logs hold no profile, prompt or briefing text, and aren't saved (add `2> run.log` to keep them).

## Troubleshooting

| Symptom | Fix |
| --- | --- |
| A port is already in use | Pick others, for example `make dev BACKEND_PORT=8011 FRONTEND_PORT=5183` |
| The briefings' sources look random | The demo ran without a key. Set it, then `make demo-clean` and `make demo` |
| "Could not load users." | The backend isn't running, or the frontend forwards to the wrong port |
| `401 Unknown or missing user` | Send `X-User-Id` with an id from `GET /api/v1/login/users` |
| Tests say Postgres or Qdrant isn't running | `make stores` |
| `the stores aren't set up` | `make migrate` |
| `python-dotenv could not parse statement` | A line in `.env` isn't `KEY=value` |
