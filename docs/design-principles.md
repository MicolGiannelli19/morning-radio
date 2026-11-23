# Design principles

How code in this repo is shaped. This is the single source of truth for the `design-review` skill and its CI check (`.github/workflows/design-review.yml`), and the standards source `/code-review` reads.

Two tiers:

- **Rules** fail the check. Each one is checkable against a diff: the reviewer can point at a line and quote the rule.
- **Preferences** are judgement calls. The check comments on them and never fails because of them.

Anything ruff, mypy or the test suite already enforces is out of scope for review; the list at the end says which.

## Rules

### R1. Components sit behind interfaces

Every pipeline component (source loader, cleaner, dater, enricher, chunker, embedder, LLM client, record store, vector store, and any new stage) is a `typing.Protocol`. Code that uses a component depends on the Protocol and receives the adapter as a constructor or function argument, as `IndexPipeline.__init__` does.

Concrete adapters are constructed in one composition root per project: `rag/brief/cli.py` for the RAG pipeline, `backend/app/api/deps.py` for the API. A violation is a module outside a composition root that constructs or imports a concrete adapter of another component.

_Why_: each component can be swapped for another (`code-structure.md`), and tests can run every stage offline.

### R2. Every interface has an offline fake and a contract test

Each Protocol ships with an offline adapter: no network, deterministic, in the same module (`FakeEmbedder`, `InMemoryVectorStore`). Behaviour the Protocol promises in its docstrings is pinned by a contract test that every adapter runs (see `rag/tests/test_stores.py` and `backend/tests/test_store.py`). A new adapter is added to that test's parametrisation; a new Protocol arrives with its fake and its contract test in the same change.

### R3. Every module is tested through its interface

A new or changed module under `backend/app`, `backend/scripts`, `rag/rag`, `rag/brief` or `frontend/src` comes with tests in the matching place that exercise the new behaviour: `backend/tests/`, `rag/tests/` (`rag/tests/index/` for `rag/rag/index/`, `rag/tests/brief/` for `rag/brief/`) or `frontend/src/<module>.test.ts(x)`. Tests call the module's interface, not its private helpers (`_name`).

### R4. Source checks live in the checks registry

A rule that decides whether a source is rejected, flagged or failed is a check in `rag/rag/index/checks`, registered at one of its hooks (`on_load`, `after_clean`, `after_enrich`) with its thresholds in the checks config ([ADR 0003](adr/0003-checks-package.md)). Pipeline stages call `checks.run(hook, source)` and contain no source-quality `if`s of their own.

### R5. Sized for many users and a stream of sources

The sample data (273 sources, two users) is never the size a design is built for. Memory and work per call stay bounded as users and sources grow:

- Sources, chunks, users and briefings are streamed, paged or queried. A collection that grows with the whole corpus or user base is never fully loaded into memory. Keeping a small summary per item (an id and a length, as `_pick_one_version_per_url` does) is fine.
- A request for one user does work proportional to that user, never a scan over all users or all sources.
- Paid calls (LLM, embeddings) are batched where the provider allows it and happen only after the free checks have passed.

Offline fakes are exempt: holding everything in memory is their job.

### R6. Names use the domain language

New public names (classes, functions, fields, routes, CLI commands) use the terms in [`CONTEXT.md`](../CONTEXT.md) and never a word that file lists under _Avoid_ for that concept. Names that existed before the change are left alone.

### R7. Decisions and code move together

A change that departs from an accepted ADR in `docs/adr/` or from `docs/architecture.md` updates that document in the same change, or adds a new ADR that supersedes it. Code never quietly contradicts a settled decision.

### R8. Layering

The app (`backend/`) and the RAG pipeline (`rag/`) are separate projects that share no code and meet only in the App DB ([ADR 0006](adr/0006-pipeline-is-its-own-project.md)):

- Nothing in `rag/` imports `app`, FastAPI or Starlette, and the `rag` package never imports `brief` (enforced by `rag/tests/test_boundaries.py`).
- Nothing in `backend/` imports `rag` or `brief`, or starts a pipeline run.
- Only `brief` touches the App DB. The `rag` package takes its inputs as arguments and returns results.
- Code used by both Index and Generate sits at the top of the `rag` package. `generate/` never imports from `index/`.

In the frontend, `api.ts` is the only module that talks to the backend; components get data through it.

## Preferences

- **Deep modules.** A small interface over a lot of behaviour. Apply the deletion test: if deleting a module just moves its complexity into its callers unchanged, it was a pass-through. Vocabulary: the `codebase-design` skill.
- **Seams where something varies.** R1 makes every pipeline component swappable. Outside the pipeline components, add a Protocol only when a second adapter exists or is planned in `decisions/`.
- **Return results.** Functions return values over mutating their arguments. Side effects (stores, network, clock) sit behind the injected adapters, as `clock.py` does for time.
- **Docstrings say why.** A module docstring names the decision or ADR it implements (`"""Embed (I4) ... (decision 22)"""`) and says what it promises, not how it works.
- **One reason to change.** A module changes for one reason. A diff that edits one file for several unrelated reasons, or makes one logical change across many scattered files, signals a misplaced seam.
- **Typed data, not loose dicts.** Domain data crosses module boundaries as the dataclasses and Pydantic models in `models.py`, not `dict[str, Any]` or bare strings standing in for a concept.

## Enforced by tooling (out of scope for review)

`make check` runs in CI on every push and pull request ([ci.yml](../.github/workflows/ci.yml)) and covers: formatting and import order (ruff), the ruff lint set in `backend/pyproject.toml` and `rag/pyproject.toml`, strict typing (mypy, `tsc -b`), `print` in library code (ruff T201), the 95% coverage floor in both Python projects, the generated parts of `docs/data-model.md`, and the imports `rag/tests/test_boundaries.py` checks (R8, first bullet).
