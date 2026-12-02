# morning-radio

A personalised morning show for each listener, built from facts on the things they care about. By default it is a radio script written to be read aloud. Listeners can also ask for a written briefing, and choose between recent information and timeless fun facts.

The first source is Wikipedia, but the system is not built around it: everything Wikipedia-specific lives in one source connector.

## Status

The code is the **morning-brief** news-briefing pipeline, which runs end to end. It is being reshaped into morning-radio one epic at a time, keeping its structure:

- **Index** (`rag/rag/index/`): load → clean → date → enrich → chunk and embed → group → store, once per source
- **Generate** (`rag/rag/generate/`): retrieve → write → render, once per person
- **App** (`backend/`, FastAPI, and `frontend/`, React): serves each person their own briefings

The plan is in [decisions/requirements.md](decisions/requirements.md) (what it is, and the epics) and [CONTEXT.md](CONTEXT.md) (the terms). How it works today: [docs/architecture.md](docs/architecture.md).

## Run the demo

You need Docker (running), [uv](https://docs.astral.sh/uv/getting-started/installation/), Node.js 20.19+ or 22.12+ and `make`.

```bash
cp .env.example .env      # then set OPENAI_API_KEY in it
make install
make demo
```

`make demo` starts the stores, indexes the sample sources as of 6 May 2025, writes each person's briefing (paid OpenAI calls) and starts the app. Without a key it still runs, on stand-ins.

Open http://localhost:5173 and pick a person. To try other interests, edit a profile, run `make demo-generate` and refresh. Ctrl-C stops the app, and `make demo-clean` removes the demo's data.

To index later days into the same demo (paid):

```bash
make demo-index SOURCE=sample-data/day2_07-05-25.json AS_OF=2025-05-07
make demo-index SOURCE=sample-data/day3_08-05-25.json AS_OF=2025-05-08
```

Commands, settings and troubleshooting: [docs/development.md](docs/development.md).
