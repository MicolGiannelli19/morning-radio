# morning-brief

Writes each user a personalised morning briefing: one page of Markdown on their own interests, from sources published in the last month, with every item linked to its source.

I had never specifically built a RAG pipeline before this task, and it has been an incredibly interesting experience.

## Run it

You need [Docker](https://docs.docker.com/get-started/get-docker/) (running), [uv](https://docs.astral.sh/uv/getting-started/installation/), [Node.js](https://nodejs.org/) 20.19+ or 22.12+, `make` and `curl`. Ports 8000 and 5173 must be free.

1. **Add your OpenAI key.** Run `cp .env.example .env`. In `.env`, uncomment the `OPENAI_API_KEY` line and put your key there. Git ignores this file.
2. **Add the sources.** Put the task's file at `sample-data/sources_06-05-25.json`. It isn't in the repo.
3. **Start everything:**

   ```bash
   make install
   make demo
   ```

`make demo` starts the databases, indexes the sources as of 6 May 2025, writes both briefings and starts the app. It makes paid OpenAI calls. Without a key it still runs, but the briefings are stand-ins. If you add a key after that, run `make demo-clean` first.

## See it

Open **http://localhost:5173** and pick a person:

- **Person 1:** Healthcare Policy Analyst, USA
- **Person 2:** Tech Startup Founder, London

Each gets a different briefing. Follow a numbered link to open its source, and see the Sources list at the end for each one's date.

To try your own interests, edit a person's profile in the app, run `make demo-generate` in another terminal (paid), and refresh the page.

Ctrl-C stops the app. `make demo-clean` removes the demo's databases and briefings.

## See the steps and their output

There are two pipelines. **Index** runs once over the sources: load → clean → date → enrich → chunk and embed → group → store. **Generate** runs once per person: retrieve → write → render.

| Output | What it holds | Where to see it, after `make demo` |
| --- | --- | --- |
| **Run summary** | How many sources were loaded, indexed and rejected, why, and how they were dated | Printed by `make demo`, and kept in `demo-data/runs/` |
| **Source records** (Postgres) | One row per source: cleaned text, date, summary, and the result of each check | The command below |
| **Vectors** (Qdrant) | One per chunk of an indexed source, plus one for its title and summary, with the fields searches filter on | http://127.0.0.1:6343/dashboard#/collections/demo |
| **Briefings** | One Markdown file per person | http://localhost:5173, and the files in `demo-data/briefings/` |

In the Qdrant dashboard, **Points** lists the vectors with their text, and **Find Similar** searches from one of them. **Visualize**, then **Run**, draws them all as a map where similar texts are close together.

To count what happened to the sources, run this from the repo's root:

```bash
docker compose -p morning-brief-demo exec index-db psql -U index -c "SELECT status, status_reason, count(*) FROM source GROUP BY 1, 2 ORDER BY 3 DESC"
```

One run gave the counts below. They vary a little, because an LLM reads each source. The other 5 of the 273 sources were skipped because they repeat a URL, so they have no row of their own. If you run `make demo` again, its summary counts unchanged sources as skipped too, and their rows stay as they were.

| Result | Sources | Meaning |
| --- | --- | --- |
| `indexed` | 191 | Stored, with 1,132 vectors. 90 have a date in the last month, so only those can appear in a briefing |
| `stale_on_arrival` | 47 | Published too long before the run |
| `not_article` | 28 | A listing or index page |
| `extraction_failed` | 2 | Too little text left after cleaning |

The chunks that retrieval finds for each interest aren't saved, so only their result, the briefing, can be seen.

### Logs of the OpenAI calls

Calls aren't logged by default, so past ones can't be seen: prompts hold the user's profile, and OpenAI is told not to store them. To log the LLM call behind one briefing (prompt, answer, token counts), run this from the repo's root. It is paid, and replaces that briefing.

```bash
(cd rag && INDEX_DATABASE_URL=postgresql://index@127.0.0.1:5443/index QDRANT_URL=http://127.0.0.1:6343 \
  QDRANT_COLLECTION=demo APP_DATA_DIR=$PWD/../demo-data \
  uv run python -c "from langchain_core.globals import set_debug; set_debug(True); from brief.cli import main; main()" \
  generate --user startup-founder --as-of 2025-05-06 > ../demo-data/llm-calls.log)
```

The log is in `demo-data/llm-calls.log`, which git ignores and `make demo-clean` deletes. Embedding calls aren't in it.

## What isn't done

- The testing skill (the task's extension).
- Sources with no date we can find are left out, so many of the sample's 273 can't appear.
- Search uses a person's interests only. Position and location shape the writing.
- Retries and content moderation, which are in open PRs.
- Login is a stub: you pick a person.

- **Every requirement, and whether it was met:** [requirements-status.md](decisions/requirements-status.md)
- **The full list of gaps,** with problems seen in the first real run and what is waiting in open PRs: [known-gaps.md](decisions/known-gaps.md)

## Read more

- **How I approached it:** [step-by-step-approach.md](decisions/step-by-step-approach.md)
- **How it works:** [architecture.md](docs/architecture.md), and [notebooks](rag/notebooks/index/overview.ipynb) that show each Index step in pictures. The notebooks are documentation, not part of the program
- **Tests, commands, settings and troubleshooting:** [development.md](docs/development.md)
- **My progress, in [Linear](https://linear.app/micla-taskflow/project/morning-briefing-7c7b707e0eee):** the workspace is private, so please ask me for access. I'd like to share how the work went
