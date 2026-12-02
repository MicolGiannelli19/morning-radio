# Step-by-step approach

What I did, in order, and why. Slim on purpose: the detail is in the linked documents.

## 0. Before: morning-brief (v1)

- Built a news-briefing RAG system for a take-home brief: personalised Markdown briefings from scraped web sources, served by FastAPI, with a React UI.
- That code is the base of morning-radio.

## 1. Restart as morning-radio (2 Dec 2026)

- Changed the scope: a personalised morning **show** of facts on each listener's interests. By default it is a spoken **radio script**, and the written briefing is kept as a second format.
- Kept dates as an option: each listener chooses **recent** (a date window, like the old briefing) or **timeless** (fun facts).
- First source: Wikipedia. Rule: nothing but its source connector may know that ([requirements.md](requirements.md)).
- Kept the code and its structure as the starting point: Index, Generate, the FastAPI app and the React UI. Tagged the state before the restart as `morning-brief-v1`.
- Replaced the news-briefing requirements (the old list is kept as [morning-brief-requirements.md](morning-brief-requirements.md), since older docs cite it). Kept the docs and decisions that explain the code (`docs/`, ADRs, the rest of `decisions/`) until each epic changes it.
- Wrote what the product is and the epics in build order ([requirements.md](requirements.md)), and a glossary ([CONTEXT.md](../CONTEXT.md)).
- Added a design-review rule (R9): no source-specific code outside its connector.
- Removed everything that framed the project as a take-home task (the requirements-status page, the unbuilt testing skill), apart from this guide.
- Slimmed the docs: the guides in `docs/` went from about 18,000 words to about 4,000 (ADRs unchanged), keeping the rules and decisions and dropping what the code, tests and ADRs already say. Removed the design-review docs, the deployment example, the demo's fresh-sources plan and the old known-gaps list.
- Folded the brief (`task.md`) into [requirements.md](requirements.md), and removed the Index and Generate plans from `decisions/`, since the code, `docs/` and the ADRs now hold what was settled.
- Wrote [ADR 0008](../docs/adr/0008-connector-gives-the-source-id.md) (each connector gives its sources a stable key) and [ADR 0009](../docs/adr/0009-freshness-decides-the-date-rules.md) (date rules apply only to time-bound sources), which adapt the news-specific ADRs to the new scope.

## 2. Grilled the requirements (2 Dec 2026)

- Framed it as a portfolio project for one household that shows a good approach to scale, run with Docker Compose on a home machine and moved to the cheapest cloud host later.
- Decided: index only the household's interests; extract facts at index time and share them; add an RSS connector for recent shows; a weekly cadence from env plus a "make my show now" button; text to speech as the last v1 epic.
- Kept the epic list (now 11) and moved it to a new Linear project. Smaller questions stay open in [requirements.md](requirements.md) until their epic.
