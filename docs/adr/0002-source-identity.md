# 0002: A Source is its normalised URL, and changes are detected on cleaned text

**Status:** Accepted, 18 Nov 2026. Identity for sources that aren't plain web pages is superseded by [ADR 0008](0008-connector-gives-the-source-id.md); change detection still holds.

## Context

Sources arrive repeatedly: the same page is scraped again, sometimes with different page clutter, sometimes with real edits. Re-processing a source costs an LLM call and embeddings, so the pipeline must know when a source is new, unchanged or changed. In the sample, 5 URLs appear twice. Each pair is the same article scraped with different amounts of navigation, not a real revision.

## Decision

- A Source is identified by its **normalised URL**: lowercase host, no tracking parameters, no `#fragment`, no trailing slash.
- Changes are detected with a **hash of the cleaned text**, not the raw text. A re-scrape that only changes clutter has the same hash and is skipped at no cost.
- **Hashes are only compared when the same cleaner version made them.** When the stored version was cleaned by another one, its stored raw text is cleaned again with the current cleaner, and the new hash is compared with that. A source with no stored raw text (rejected on load) is processed.
- **Latest wins.** A new hash replaces the old version, which is processed again, and the old hash is logged. Old versions are not kept.
- When both versions arrive in the same run, there is no "latest", so the one with the **longer cleaned text** wins, among the versions that passed the `on_load` checks. A bad copy never displaces a good one.

## Consequences

- A change to the cleaner can change hashes. That is why a new cleaner version is never applied automatically to an unchanged page, only by an explicit backfill: until then the page is skipped, and keeps the hash and cleaner version it was stored with.
- The raw text has to be kept. Until the backfill, a page that comes back is cleaned one extra time.
- There is no version history. If one is ever needed, it is a new table, not a change to identity.
- The same story on different URLs is a separate concern, handled by near-duplicate grouping (`cluster_id`).
