# 0003: Source checks live in their own package with a registry

**Status:** Accepted, 18 Nov 2026

## Context

Sources can fail in many different ways: invalid input, unsafe links, unsafe content, prompt injection, failed extraction, non-articles, no date, temporary API errors. Each needs different handling, and the list of checks and their thresholds will change often. Spreading `if` statements through the pipeline stages would mean every new check edits pipeline code.

Checks need data that exists only at certain points: URL checks need only the raw record, extraction needs cleaned text, and `not_article` needs the LLM's output.

## Decision

- A `checks` package with a **registry**. Each check declares its name, the hook it runs at (`on_load`, `after_clean`, `after_enrich`), its cost tier, and a result: `pass`, `reject:<reason>`, `flag:<reason>` or `fail:<reason>`.
- Thresholds, the domain blocklist and which checks are on live in **one config file**.
- The pipeline calls `checks.run(hook, source)` at **three fixed points** and nothing else. Adding, removing or retuning a check never touches pipeline code.
- Every source ends with exactly one status: `indexed`, `skipped`, `rejected:<reason>`, `flagged:<reason>`, `failed:<reason>` or `dead`. Rejections are permanent, failures are retried with growing delays, and three failures make a source `dead`.
- Cheap checks run before paid steps, so a bad source costs nothing.

A separate deployable checks service was considered and rejected for now: it adds a service to run without adding anything the package doesn't already give.

## Consequences

- One place to read, test and change every check. Each check is tested on its own against fixtures.
- A check that needs data from a new point in the pipeline means adding a fourth hook, which is a deliberate pipeline change.
- Because the package sits behind an interface, moving it into its own service later is mechanical.
