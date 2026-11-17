# morning-brief

Personalised Markdown briefings for two profiles, built from `sources_06-05-25.json` and served by a FastAPI backend.

- The brief from the assessors: `task.md`
- The plan (epics) and the reasoning behind decisions, written for the assessors: `decisioin.md`
- Engineering preferences: every module is tested, and each pipeline component (embedding model, store, LLM, source loader) can be swapped for another (`code-strucure.md`)

## Agent skills

### Issue tracker

Issues, specs and wayfinder maps live in Linear (the morning-brief project), managed through the Linear MCP server. Code and PRs stay on GitHub. See `docs/agents/issue-tracker.md`.

### Triage labels

The five default roles, each label named after its role (`needs-triage`, `needs-info`, `ready-for-agent`, `ready-for-human`, `wontfix`). See `docs/agents/triage-labels.md`.

### Domain docs

Single-context: one `CONTEXT.md` and `docs/adr/` at the repo root, created lazily by `/domain-modeling`. See `docs/agents/domain.md`.
