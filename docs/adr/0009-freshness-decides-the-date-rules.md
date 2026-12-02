# 0009: Date rules apply only to time-bound sources

**Status:** Accepted, 2 Dec 2026, to be built in epic 3. Amends [ADR 0001](0001-postgres-records-qdrant-vectors.md) (expiry) and [ADR 0003](0003-checks-package.md) (the date checks).

## Context

morning-brief made briefings from news, so every source needed a published date and nothing older than a month mattered. Index rejects a source as `stale_on_arrival` when it is over a month old, rejects one it still can't date after enrichment, and a nightly job deletes everything that passes out of the one-month window.

morning-radio adds timeless shows, built from sources such as Wikipedia articles. Most have no published date, and their age doesn't make them less useful. Under the current rules, Index would reject almost all of them.

## Decision

- **Each connector says whether its sources are time-bound** (news, RSS: their date is what makes them useful) **or timeless** (reference such as Wikipedia: no date needed). It is a field on the source document, set by the connector, so no later stage checks what kind of source it has.
- **Time-bound sources keep every date rule:** rules then the LLM for the date, `stale_on_arrival`, rejection when still undated, and expiry one month after their published date.
- **Timeless sources skip them:** no date is needed, they are never stale, and they don't expire with age. They are removed when their connector says the source is gone, and are re-indexed when their cleaned text changes (ADR 0002).
- **The checks stay in the registry** ([ADR 0003](0003-checks-package.md)). The date checks pass a timeless source instead of the pipeline skipping them, so the stages stay free of source-quality `if`s.
- **Retrieval filters by the show's freshness:** a recent show searches time-bound sources inside its window, and a timeless show searches everything, dated or not.

## Consequences

- Timeless sources aren't bounded by the one-month window, so the store grows with what the connectors pick, not with time. Each connector has to bound what it fetches (see the open decision on which Wikipedia articles to index).
- Source records of timeless sources go in a partition of their own, never dropped by the nightly expiry, as undated sources already do.
- A timeless show can use dated sources too. A recent show never uses an undated one.
