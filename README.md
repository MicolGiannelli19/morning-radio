# morning-brief

Writes each user a personalised morning briefing: one page of Markdown on their own interests, from sources published in the last month, with every item linked to its source.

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

## What isn't done

- The testing skill (the task's extension).
- Sources with no date we can find are left out, so many of the sample's 273 can't appear.
- Search uses a person's interests only. Position and location shape the writing.
- Retries and content moderation.
- Login is a stub: you pick a person.

## Read more

- **How I approached it:** [step-by-step-approach.md](decisions/step-by-step-approach.md)
- **How it works:** [architecture.md](docs/architecture.md), and [notebooks](rag/notebooks/index/overview.ipynb) that show each Index step in pictures. The notebooks are documentation, not part of the program
- **Tests, commands, settings and troubleshooting:** [development.md](docs/development.md)
- **My progress, in [Linear](https://linear.app/micla-taskflow/project/morning-briefing-7c7b707e0eee):** the workspace is private, so please ask me for access. I'd like to share how the work went
