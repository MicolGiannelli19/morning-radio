# Decisions.md


In this document I plan to detail what my core decisions, tool choices and process as I go about creaating this project. This document should serve the process of sharing my thinking process with the ascessors as Serindipity AI and help them understand how I work as an engineneer


## Step 1 high Level plan 

I started by disecting what was asked of me in the project and prepared a first set of requirements. After a second pass over the brief and the data, I added date filtering, relevance ranking, briefing generation, the testing skill, delivery and an evaluation dashboard.

The requirements below are listed in the order I plan to build them. Backend and UI come first as a walking skeleton: a FastAPI endpoint that returns a placeholder briefing, and a minimal UI that shows it. That gives an end-to-end app from day one, and each pipeline requirement after it replaces part of the placeholder with real output.

- **Requirement 1 (backend):** required, and it has to be FastAPI. Starts as a skeleton with a briefing endpoint per user that returns placeholder Markdown.
- **Requirement 2 (UI):** required, though the brief says the frontend won't be judged. I'm keeping the UI minimal. I still want to show that I've thought about **which data each person is allowed to see**: a briefing is built from a person's profile (role, interests, location), so one user shouldn't be able to request or view another user's briefing. Rather than building full login, I'll scope the API per user so that access control can be added in one place later.
- **Requirement 3 (ingestion and cleaning):** this is the core of the task. The sources file holds 273 already-scraped web pages, but the text is raw markdown full of navigation links and iframes, so it needs cleaning and parsing before anything else.
- **Requirement 4 (date extraction and filtering):** the sources have no published-date field, and only 39 of the 273 have a date in the URL. Dates must be extracted (from the URL, the page text, or with the LLM), anything older than 06/04/25 dropped, and a rule set for sources whose date can't be found.
- **Requirement 5 (store):** in practice this will be an embeddings store, since the task asks for an OpenAI embedding model.
- **Requirement 6 (relevance ranking per profile):** embed each profile's interests and location, then retrieve and rank sources against them (US health policy for Person 1, UK/London startup and AI news for Person 2).
- **Requirement 7 (briefing generation):** GPT-5.6 luna writes a Markdown briefing in which every claim is cited back to its source URL. This replaces the placeholder from Requirement 1.
- **Requirement 8 (testing skill):** an [Agent Skill](https://agentskills.io/home) that a coding agent can use to start the server and check the output: valid Markdown, citations present, no out-of-range sources.
- **Requirement 9 (evaluation dashboard):** a dashboard to observe and rank how the models and pipeline settings perform, so that choices like which embedding model or prompt to use are based on measurements rather than guesswork. Each briefing run is logged with its configuration (embedding model, prompt version, retrieval settings) and scored on:
  - **Freshness:** share of cited sources inside the 1-month window.
  - **Relevance:** how well the retrieved sources match the profile's interests (an LLM judge or a small hand-labelled set).
  - **Grounding:** share of claims backed by a cited source, and citations that point to real source URLs.
  - **Cost and latency:** tokens used and time per briefing.

  Runs are ranked side by side on these scores. The testing skill (Requirement 8) and the dashboard share the same checks: the skill runs them, and the dashboard shows the results over time.
- **Requirement 10 (web scraper) — optional:** it is unclear whether `sources_06-05-25.json` is an example of the input format or the complete dataset. If it's an example, the system would need to fetch more sources automatically for each person. Because the brief also says nothing may be more than 1 month older than 06/05/25, new scraping could pull in out-of-range content. I'm treating the scraper as optional, building against the provided file first and designing ingestion so that a scraper could plug in later. I've asked the team which they intended.
- **Requirement 11 (private user data) — optional:** extend the briefing beyond public sources with information unique to each user, such as their calendar (a briefing on today's meetings), saved reading or their company's internal documents. This would need explicit consent from each user, connectors per data source, and strict per-user isolation in the store and the API. The access scoping from Requirement 2 is designed with this in mind.
- **Requirement 12 (delivery):** README with run instructions, standard Python (no notebooks), automated tests, private GitHub repo. Tests are written alongside each requirement; the README and repo are finalised last.

## Assumptions

- **Briefings are built from public information; personalisation comes from the profile.** All 273 sources are public web pages (`source_type: "web_results"`, from 135 sites such as news outlets, gov.uk, cms.gov, fda.gov and EU institutions), and the task provides no private data such as emails or calendars. The profile (role, interests, location) decides which public sources are selected and how they are framed. Pulling in private data is listed as an optional extension (Requirement 11).

## Open questions sent to the team

- Is `sources_06-05-25.json` the full input for the briefing, or an example of the format, with the system expected to gather new sources for each person?
