# 0008: Each source connector gives its sources a stable key

**Status:** Accepted, 2 Dec 2026, to be built in epic 2. Supersedes the identity rule of [ADR 0002](0002-source-identity.md) for sources that aren't plain web pages.

## Context

ADR 0002 identifies a source by its normalised URL. That suits scraped web pages, where the URL is all there is. It doesn't suit every source morning-radio will use: a Wikipedia article's URL changes when the article is renamed, and a book or a listener's own document may have no URL at all. Only the connector knows what stays fixed for its kind of source, and nothing after it may know about any kind of source.

## Decision

- **Every connector gives each source a stable key**, a string that stays the same for as long as the source is the same thing:
  - web pages: the normalised URL, as in ADR 0002, unchanged
  - Wikipedia: the article's page id, as `https://<lang>.wikipedia.org/?curid=<page id>`, which survives renames. The source keeps its current article URL separately, for display and attribution
- **The source id is made from the key** with `source_id_for`, as today (a UUIDv5), so ids of web sources don't change.
- **The rest of ADR 0002 holds for every source:** a change is found by a hash of the cleaned text, the latest version wins, and old versions aren't kept.

## Consequences

- Stages after the connector see only the source id and the URL to show. None of them parses a URL to identify a source.
- A new connector has to choose its key. If its sources have no stable key, it can't skip unchanged ones.
- The same article reached two ways (a web scrape of a Wikipedia page and the Wikipedia connector) gets two ids. Near-duplicate grouping still groups them.
