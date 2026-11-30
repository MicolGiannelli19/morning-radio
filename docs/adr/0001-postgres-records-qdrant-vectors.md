# 0001: Postgres for source records, Qdrant for vectors

**Status:** Accepted, 18 Nov 2026

## Context

The Index pipeline must serve the design target in [index-pipeline.md](../../decisions/index-pipeline.md): 100,000 new sources a day kept for one month (about 15M live chunks), and per-user retrieval for 1,000,000 users with about 5 interests each (about 5M filtered vector searches a day, roughly 700 a second at peak). Searches filter on published date and region. The sample file is tiny, but the design is sized for the target.

Options considered:

- **pgvector in the app's Postgres.** Simple and transactional, and comfortable at a few million vectors. At the target, the search load would compete with the app's own database.
- **Pinecone (serverless).** Production-ready with nothing to operate, but local development, tests and the assessors' runs would depend on an account or an emulator, and it ties the project to one vendor.
- **Qdrant.** Open source, the same Docker image locally as in production, strong filtered search, built-in keyword + vector search, vector compression, sharding and replicas, and a managed cloud if wanted.

## Decision

- **Postgres** (its own server, separate from the app's database) holds Source records, statuses, check results and versions, and a record of each Index run. It is the source of truth. The `rag` package owns its migrations.
- **Qdrant** holds chunk vectors and one title-and-summary vector per source, with the fields searches filter on (`source_id`, `published_at`, `regions`, `language`, `cluster_id`, `is_primary`, `embedding_model`).
- Writes to Qdrant are idempotent upserts keyed by chunk id. A source is marked `indexed` only after its upsert succeeds. A nightly reconcile job repairs drift.
- A nightly expiry job deletes vectors older than `as_of − 1 month` and drops the matching weekly Postgres partitions.
- Both stores sit behind interfaces (`VectorStore`, `SourceRecordStore`) with one shared set of contract tests that every implementation must pass.
- Postgres also keeps the failed and dead sources, each with the version to try again, in a table of their own behind `FailedSourceStore`. A failure decides nothing about the version that is indexed, so it isn't part of the Source record ([decision 25](../../decisions/index-pipeline.md#checks-and-statuses-adr-0003)).

## Consequences

- Two stores to keep consistent, handled by "Postgres first, vectors upserted, then mark indexed" plus reconcile.
- One more Postgres server and Qdrant in Compose. Index and app records can't be joined, so citations store source ids and URLs as plain values.
- Switching to pgvector (for small setups) or Pinecone means one new `VectorStore` class that passes the contract tests.
- Revisit if Qdrant's operating cost outweighs a managed service, or if the target changes by an order of magnitude.
