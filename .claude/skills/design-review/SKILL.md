---
name: design-review
description: Check a branch's diff against this repo's design rules and give a pass/fail verdict. Use before opening a PR, when asked whether a change follows the design rules, or when CI runs the design check.
argument-hint: "[base ref, default origin/main]"
---

Review the diff between `HEAD` and a base ref against the [rules](#rules) and [preferences](#preferences) below. They are the only rulebook: every finding cites one by id or heading, and anything else is out of scope. If the diff edits this file, review against the rules as loaded here.

## 1. Pin the diff

The base is the argument, or `origin/main` if none was given. Run `git rev-parse <base>`, then `git diff --stat <base>...HEAD`. If the ref does not resolve, or the diff is empty, stop and report that as the verdict's summary with `verdict: "pass"` and no findings.

Done when you have the list of changed files and the full diff (`git diff <base>...HEAD`).

## 2. Load the references

Read what the diff makes relevant: `CONTEXT.md` when new public names appear (R6), the ADRs and `docs/architecture.md` sections the changed modules implement (R7), and the existing Protocol, fake and contract test for any component the diff touches (R1, R2).

## 3. Apply every rule to every changed file

Walk the rules R1 to R9 against each changed file, then the preferences. Read surrounding code when a hunk alone cannot settle a rule: for R3, look for the matching test file; for R1, check whether a constructed class is a concrete adapter.

- A **rule** finding needs a file, a line, the rule id, and the quoted code. If you cannot quote the line that breaks the rule, it is not a rule finding.
- A **preference** finding is phrased as a judgement ("possible pass-through: ...") and never affects the verdict.
- Skip anything listed under _Enforced by tooling_.
- Report each problem once, under the most specific rule.

Done when every rule has been checked against every changed file, and each one either passed or has a finding with a quoted line.

## 4. Report

Verdict is `fail` if there is at least one rule finding, otherwise `pass`.

When a JSON schema was supplied (CI), return exactly that object. Otherwise print:

```
## Design review: PASS | FAIL

### Rules
- **R3** `rag/rag/index/rank.py:12`: <one sentence>. `<quoted line>` → <fix>

### Preferences
- **Deep modules** `path:line`: <one sentence>

<one line: n rule findings, m preferences, worst issue>
```

Leave out an empty section. Keep the whole report under 400 words; a long list of preferences is trimmed to the five that matter most.

## Rules

Rules fail the check. Each one is checkable against a diff: you can point at a line and quote the rule.

### R1. Components sit behind interfaces

Every pipeline component (source loader, cleaner, dater, enricher, chunker, embedder, LLM client, record store, vector store, and any new stage) is a `typing.Protocol`. Code that uses a component depends on the Protocol and receives the adapter as a constructor or function argument, as `IndexPipeline.__init__` does.

Concrete adapters are constructed in one composition root per command: `rag/brief/cli.py` for the RAG pipeline, `rag/eval/cli.py` for the evals, `backend/app/api/deps.py` for the API. A violation is a module outside a composition root that constructs or imports a concrete adapter of another component.

_Why_: each component can be swapped for another, and tests can run every stage offline.

### R2. Every interface has an offline fake and a contract test

Each Protocol ships with an offline adapter: no network, deterministic, in the same module (`FakeEmbedder`, `InMemoryVectorStore`). Behaviour the Protocol promises in its docstrings is pinned by a contract test that every adapter runs (see `rag/tests/test_stores.py` and `backend/tests/test_store.py`). A new adapter is added to that test's parametrisation; a new Protocol arrives with its fake and its contract test in the same change.

### R3. Every module is tested through its interface

A new or changed module under `backend/app`, `backend/scripts`, `rag/rag`, `rag/brief` or `frontend/src` comes with tests in the matching place that exercise the new behaviour: `backend/tests/`, `rag/tests/` (`rag/tests/index/` for `rag/rag/index/`, `rag/tests/brief/` for `rag/brief/`) or `frontend/src/<module>.test.ts(x)`. Tests call the module's interface, not its private helpers (`_name`).

### R4. Source checks live in the checks registry

A rule that decides whether a source is rejected, flagged or failed is a check in `rag/rag/index/checks`, registered at one of its hooks (`on_load`, `after_clean`, `after_date`, `after_enrich`) with its thresholds in the checks config ([ADR 0003](../../../docs/adr/0003-checks-package.md)). Pipeline stages call `checks.run(hook, source, as_of)` and contain no source-quality `if`s of their own.

### R5. Sized for many users and a stream of sources

The sample data (273 sources, two users) is never the size a design is built for. Memory and work per call stay bounded as users and sources grow:

- Sources, chunks, users and briefings are streamed, paged or queried. A collection that grows with the whole corpus or user base is never fully loaded into memory. Keeping a small summary per item (an id and a length, as `_pick_one_version_per_url` does) is fine.
- A request for one user does work proportional to that user, never a scan over all users or all sources.
- Paid calls (LLM, embeddings) are batched where the provider allows it and happen only after the free checks have passed.

Offline fakes are exempt: holding everything in memory is their job.

### R6. Names use the domain language

New public names (classes, functions, fields, routes, CLI commands) use the terms in [`CONTEXT.md`](../../../CONTEXT.md) and never a word that file lists under _Avoid_ for that concept. Names that existed before the change are left alone.

### R7. Decisions and code move together

A change that departs from an accepted ADR in `docs/adr/` or from `docs/architecture.md` updates that document in the same change, or adds a new ADR that supersedes it. Code never quietly contradicts a settled decision.

### R8. Layering

The app (`backend/`) and the RAG pipeline (`rag/`) are separate projects that share no code and meet only in the App DB ([ADR 0006](../../../docs/adr/0006-pipeline-is-its-own-project.md)):

- Nothing in `rag/` imports `app`, FastAPI or Starlette, and the `rag` package never imports `brief` or `eval` (enforced by `rag/tests/test_boundaries.py`).
- Nothing in `backend/` imports `rag` or `brief`, or starts a pipeline run.
- Only `brief` touches the App DB. The `rag` package takes its inputs as arguments and returns results.
- Code used by both Index and Generate sits at the top of the `rag` package. `generate/` never imports from `index/`.

In the frontend, `api.ts` is the only module that talks to the backend; components get data through it.

### R9. Source-specific code stays in its connector

Only a source connector (today the loaders in `rag/rag/index/loaders.py`) may know about one kind of source: its API, URL shapes, markup, licence or how its sources are picked. Every stage after it works only on the source's fields. A violation is new source-specific code outside its connector: a `wikipedia` import, a Wikipedia URL or markup pattern, or a branch on the kind of source in a later stage.

One exception: a one-off script under `rag/eval/` that fetches the eval set's sample data before its connector exists, whose docstring says it is thrown away once the connector is built. Today that is `rag/eval/fetch_sources.py`, until Epic 2. Nothing may import it.

_Why_: Wikipedia is the first source of morning-radio, not the only one. A new kind of source must be one new connector and nothing else ([requirements.md](../../../decisions/requirements.md)).

## Preferences

Preferences are judgement calls. Comment on them; they never fail the check.

- **Deep modules.** A small interface over a lot of behaviour. Apply the deletion test: if deleting a module just moves its complexity into its callers unchanged, it was a pass-through. Vocabulary: the `codebase-design` skill.
- **Seams where something varies.** R1 makes every pipeline component swappable. Outside the pipeline components, add a Protocol only when a second adapter exists or is planned in `decisions/`.
- **Return results.** Functions return values over mutating their arguments. Side effects (stores, network, clock) sit behind the injected adapters, as `clock.py` does for time.
- **Docstrings say why.** A module docstring names the ADR it implements, if any, and says what it promises, not how it works.
- **One reason to change.** A module changes for one reason. A diff that edits one file for several unrelated reasons, or makes one logical change across many scattered files, signals a misplaced seam.
- **Typed data, not loose dicts.** Domain data crosses module boundaries as the dataclasses and Pydantic models in `models.py`, not `dict[str, Any]` or bare strings standing in for a concept.

## Enforced by tooling (out of scope for review)

`make check` runs in CI on every push and pull request ([ci.yml](../../../.github/workflows/ci.yml)) and covers: formatting and import order (ruff), the ruff lint set in `backend/pyproject.toml` and `rag/pyproject.toml`, strict typing (mypy, `tsc -b`), `print` in library code (ruff T201), the 95% coverage floor in both Python projects, the generated parts of `docs/data-model.md`, and the imports `rag/tests/test_boundaries.py` checks (R8, first bullet).
