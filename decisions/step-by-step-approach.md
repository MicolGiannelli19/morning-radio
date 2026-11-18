# Step-by-step approach

What I did, in order, and why. The detail is in the linked documents.

## 1. Requirements

- Broke the brief into requirements in build order, plus my assumptions and the questions I sent to the team ([requirements.md](requirements.md)).
- Walking skeleton first: an API and UI with placeholder briefings. Each pipeline step then replaces part of the placeholder.

## 2. Architecture, from high level to low level

- One page for the whole system: the Index pipeline, the Generate pipeline, the FastAPI backend, the frontend and storage ([architecture.md](../docs/architecture.md)).
- Then one design document per part, and a shared vocabulary for code and docs ([CONTEXT.md](../CONTEXT.md)).
- Sized for 1M users and 100k new sources a day, not for the 273-source sample.

## 3. Where the pipelines run

- Compared eight layouts, from running inside the API to a separate microservice ([process-layout-options.md](process-layout-options.md)).
- Chose the simplest: `brief index` and `brief generate` are commands, and the API only reads their results. Workers or a queue come later, as loops around the same functions.
- The pipeline is its own package and never imports FastAPI or the app's database, so it is testable and every part can be swapped.

## 4. Walking skeleton: backend and frontend

- FastAPI, cut down from full-stack-fastapi-template, plus React and Vite. It serves placeholder briefings under `/me`, so each user only reaches their own.
- Storage behind interfaces (files now, Postgres later), stub login in one function, and briefing Markdown treated as untrusted.
- 28 backend and 11 frontend tests.

## 5. Index pipeline design

- Compared options for storage, search, cleaning, dating, retrieval and frameworks ([rag-pipeline-options.md](rag-pipeline-options.md)), then settled every Index decision ([index-pipeline.md](index-pipeline.md)).
- Three ADRs:
  - [0001](../docs/adr/0001-postgres-records-qdrant-vectors.md): Postgres for source records, Qdrant for vectors
  - [0002](../docs/adr/0002-source-identity.md): a source is identified by its normalised URL, and changes are found with a hash of its cleaned text
  - [0003](../docs/adr/0003-checks-package.md): checks live in their own package
- Free checks come before paid steps, every source goes through the LLM once (never once per user), and only the last month is kept.

## 6. Index walking skeleton (MIC-31)

- `brief index` runs every stage end to end and offline, with a stand-in for each. Later issues swap them out one at a time.
- Built test-first at each interface, and reviewed against the standards and the spec before opening the PR.
- On the sample: 273 sources loaded, 268 indexed, and 5 skipped as duplicates.

## 7. Design review in CI

- Wrote the design principles down as rules that can be checked against a diff ([design-principles.md](../docs/design-principles.md)). They come from patterns already in the code: interfaces with offline fakes, contract tests, the checks registry, sizing for scale, and names from `CONTEXT.md`.
- A `design-review` Claude skill checks each PR against them. Breaking a rule fails the check; preferences only get a comment. Linters and tests cover what tools can check, and the review covers only what they can't.
- Considered a third-party review app (such as CodeRabbit or Copilot code review), a ready-made review action with its default prompt, linters and tests alone, and a local-only check ([design-review-options.md](design-review-options.md)). The ready-made options review against general good practice, not my rules, and give no pass/fail to block a merge on. Linters can't judge design. So I kept the ready-made action only to run Claude, with my own skill and rules.
- Linters and tests run in CI too (`make check`, free and exact), so each rule sits in the cheapest check that can enforce it, and the review covers only design.
- It runs on my Claude subscription instead of the API, so it costs nothing extra.
- Every part can be swapped: the rules, the model, how it's paid for, the reviewer itself, and where the report goes. They connect only through one JSON verdict ([design-review.md](../docs/design-review.md)).
- Challenge: in CI the skill silently wasn't found and Claude improvised a review of the wrong diff. A debug run showed that the action, for security, swaps the PR's `.claude/` for the base branch's copy, and the base didn't have the skill yet. So the workflow now skips the review until the skill is on the base branch.
- Its first run, on the MIC-31 commit, found 4 rule findings: missing contract tests for the loader and the embedder, paid calls that aren't batched, and `cluster_id` breaking the naming rule.

## Next

- The real Index stores (MIC-32), the checks package (MIC-33), then real cleaning, dating and enrichment.
- The Generate pipeline, the App DB, profile editing and the evaluation dashboard.
