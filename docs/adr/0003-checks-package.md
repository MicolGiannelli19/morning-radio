# 0003: Source checks live in their own package with a registry

**Status:** Accepted, 18 Nov 2026. A fourth hook, `after_date`, was added on 23 Nov 2026 for `stale_on_arrival`, which needs the date and must run before the paid read.

## Context

Sources can fail in many different ways: invalid input, unsafe links, unsafe content, prompt injection, failed extraction, non-articles, no date, temporary API errors. Each needs different handling, and the list of checks and their thresholds will change often. Spreading `if` statements through the pipeline stages would mean every new check edits pipeline code.

Checks need data that exists only at certain points: URL checks need only the raw record, extraction needs cleaned text, and `not_article` needs the LLM's output.

## Decision

- A `checks` package with a **registry**. Each check declares its name, the hook it runs at (`on_load`, `after_clean`, `after_date`, `after_enrich`), its cost tier, and a result: `pass`, `reject:<reason>`, `flag:<reason>`, `fail:<reason>`, or `skip:<reason>` when the check can't run (such as Web Risk with no key).
- Thresholds, the domain blocklist and which checks are on live in **one config file**.
- The pipeline calls `checks.run(hook, source, as_of)` at **four fixed points** and nothing else. The as-of date is passed in because a run asks the clock once. Only a check that compares dates sees it. Adding, removing or retuning a check never touches pipeline code. Every registered check must have a config entry and the other way round, so a check is never off by accident.
- Every source ends with exactly one status: `indexed`, `skipped`, `rejected:<reason>`, `flagged:<reason>`, `failed:<reason>` or `dead`. Rejections are permanent, failures are retried with growing delays, and three failures make a source `dead`. `failed` and `dead` are kept apart from the Source record, which still holds the status of the version that is indexed ([decision 25](../../decisions/index-pipeline.md#checks-and-statuses-adr-0003)). Only an error no source could get past, such as a refused API key, stops the run instead (`RunFatal`).
- Cheaper checks run first, and the first rejection or failure stops the source, so a source a free check stops costs nothing. Checks are ordered by cost only within a hook, so a paid check must also run after the unchanged-page skip or cache its answers (for Web Risk, see [decision 26](../../decisions/index-pipeline.md#checks-and-statuses-adr-0003)).

A separate deployable checks service was considered and rejected for now: it adds a service to run without adding anything the package doesn't already give.

## Consequences

- One place to read, test and change every check. Each check is tested on its own against fixtures.
- A check that needs data from a new point in the pipeline means adding a hook, which is a deliberate pipeline change. `after_date` was the first.
- Because the package sits behind an interface, moving it into its own service later is mechanical.
