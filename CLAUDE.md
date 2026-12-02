# morning-radio

A personalised morning show for many listeners, built by a RAG pipeline from facts in indexed sources, served by a FastAPI backend. Each listener chooses a format (radio script by default, or written briefing) and a freshness (recent or timeless). Wikipedia is the first source, but nothing outside its source connector may assume that.

- The domain language: `CONTEXT.md`. Use its terms, and never the words it lists under _Avoid_
- What the product is, the epics in build order, constraints and open decisions: `decisions/requirements.md`
- The step-by-step approach: `decisions/step-by-step-approach.md`. Keep it slim and in bullet points, so I can report on how I did this project later. Add a bullet when something is decided or built
- Options considered and proposals (working documents): the rest of `decisions/`
- Final, settled design: `docs/` (starting with `docs/architecture.md`), with ADRs in `docs/adr/`. Until an epic changes it, `docs/` describes the code as it is (the morning-brief news pipeline). Progress goes in `decisions/step-by-step-approach.md` and Linear, not in `docs/`
- Backend conventions, testing and core decisions: `docs/backend.md`. Data model: `docs/data-model.md`, whose model reference is generated (`cd backend && uv run python -m scripts.gen_data_model_doc`); `pytest` fails if it is stale
- RAG pipeline layout, rules and tests: `docs/rag/rag.md`. The RAG pipeline (`rag/`) and the app (`backend/`) are separate uv projects with their own venvs: run `uv` commands in the right folder
- How the project is tested and what each test covers: `docs/ci-and-testing/testing.md`
- Design rules every change is checked against: `.claude/skills/design-review/SKILL.md`. Run `/design-review` before opening a PR. CI runs the same check (`.github/workflows/design-review.yml`)
- The code started as morning-brief, a news-briefing pipeline (its state before the restart is in the git tag `morning-brief-v1`). Keep its structure (Index: load → clean → date → enrich → chunk and embed → group → store; Generate: retrieve → write → render; the FastAPI app and React UI) and reshape it one epic at a time

## Engineering rules

- Every module is tested, and every pipeline component (source connector, cleaner, chunker, embedding model, vector store, record store, LLM) can be swapped for another
- **Not built for Wikipedia.** Source-specific code lives only in its connector. Everything after it works on source documents
- **Design for scale, not for the sample.** Thousands of listeners, thousands of interests, a constant stream of sources. Work per source happens once and is shared. Work per listener is proportional to that listener. Sample data is only for tests and the demo
- The repo is private, but never rely on that: no secrets or listener details are ever committed

## Agent skills

### Issue tracker

Issues, specs and wayfinder maps live in Linear, managed through the Linear MCP server. Code and PRs stay on GitHub. See `docs/agents/issue-tracker.md`.

### Triage labels

The five default roles, each label named after its role (`needs-triage`, `needs-info`, `ready-for-agent`, `ready-for-human`, `wontfix`). See `docs/agents/triage-labels.md`.

### Domain docs

Single-context: one `CONTEXT.md` and `docs/adr/` at the repo root, created lazily by `/domain-modeling`. See `docs/agents/domain.md`.
