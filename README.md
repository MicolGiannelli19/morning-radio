# morning-brief



Personalised Markdown morning briefings for specific profiles

## Project tracking

The plan and progress are tracked in Linear:

**[Morning Briefing project in Linear](https://linear.app/micla-taskflow/project/morning-briefing-7c7b707e0eee)**

Issues live there; code and pull requests stay on GitHub.

## Repository guide

| File | What it holds |
| --- | --- |
| [task.md](task.md) | The brief from the assessors |
| [decisioin.md](decisioin.md) | The plan (requirements in build order) and the reasoning behind each decision |
| [code-strucure.md](code-strucure.md) | Engineering preferences: every module tested, every pipeline component swappable |
| `sources_06-05-25.json` | The 273 scraped web sources the briefings are built from |
| [docs/agents/](docs/agents/) | How coding agents work with this repo (issue tracker, triage labels, domain docs) |

## Running the program

Not yet runnable: the FastAPI backend is the first requirement being built. Setup and run instructions will be added here as it lands.

The OpenAI API key goes in a `.env` file in the repo root. It is git-ignored, so it won't be committed.
