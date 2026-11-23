# morning-brief

Personalised Markdown briefings for many users, built from a continuous feed of web sources and served by a FastAPI backend. The task's two profiles and `sources_06-05-25.json` are the first users and a sample of the source format.

- The brief from the assessors: `task.md`
- The requirements (epics) in build order: `decisions/requirements.md`
- The step-by-step approach and the reasoning behind decisions, written for the assessors: `decisions/step-by-step-approach.md`
- Options considered, proposals and open decisions (working documents): the rest of `decisions/`
- Final, settled architecture: `docs/` (starting with `docs/architecture.md`). It documents the system and its design. Progress (what is built so far, ticket numbers) goes in `decisions/step-by-step-approach.md` and Linear
- Backend conventions, testing and core decisions: `docs/backend.md`. Data model: `docs/data-model.md`, whose model reference is generated (`cd backend && uv run python -m scripts.gen_data_model_doc`); `pytest` fails if it is stale
- RAG pipeline layout, rules and tests: `docs/rag/rag.md`. The RAG pipeline (`rag/`) and the app (`backend/`) are separate uv projects with their own venvs: run `uv` commands in the right folder
- How the project is tested and what each test covers: `docs/ci-and-testing/testing.md`
- Engineering preferences: every module is tested, and each pipeline component (embedding model, store, LLM, source loader) can be swapped for another
- Design rules every change is checked against: in the skill, `.claude/skills/design-review/SKILL.md`. Run `/design-review` before opening a PR; CI runs the same check (`.github/workflows/design-review.yml`)
- This system should be thought out to be scalable to thousands of users and be able to support thousands of concepts
- **Design for scale, not for the sample.** `sources_06-05-25.json` (273 sources) shows what raw sources look like, not how many there will be. Two users is not the target either. Size every design choice for many users and a constant stream of sources, and keep the sample only for tests and the demo.
- Repo is currently private but never work based on the assumption the repo is private make sure information such as secrets and user details is never leaked

- I want to keep track of how I approach this project in `decisions/step-by-step-approach.md` we should keep this slim and in bullet points so I can go back and report on how I did this task

## Agent skills

### Issue tracker

Issues, specs and wayfinder maps live in Linear (the morning-brief project), managed through the Linear MCP server. Code and PRs stay on GitHub. See `docs/agents/issue-tracker.md`.

### Triage labels

The five default roles, each label named after its role (`needs-triage`, `needs-info`, `ready-for-agent`, `ready-for-human`, `wontfix`). See `docs/agents/triage-labels.md`.

### Domain docs

Single-context: one `CONTEXT.md` and `docs/adr/` at the repo root, created lazily by `/domain-modeling`. See `docs/agents/domain.md`.
