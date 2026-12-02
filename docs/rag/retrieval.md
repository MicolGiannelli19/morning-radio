# Retrieval

How a profile becomes the short list of sources a briefing is written from: the first half of the **Generate pipeline**, run per user in `brief generate`. It only reads what [ingestion](ingestion.md) stored. The steps are walked through in [generate.ipynb](../../rag/notebooks/generate.ipynb).

```mermaid
flowchart LR
    P(["Profile + window + exclude"]) --> Q["1 Query per interest"] --> S["2 Search in window"] --> M["3 Merge"] --> H["4 Hand to writer"]
    V[("Qdrant")] --> S
```

**In:** a profile, `as_of`, `window_start` (at most a month back) and `exclude`, the sources and stories the user was already sent. **Out:** about 10–12 sources, each with its summary and best chunks. The writer may cite only these.

## The steps

1. **Query per interest.** One query per interest, embedded with the same embedder as ingestion. One embedding of the whole profile would blur its topics together.
2. **Search in the window.** The most similar chunks published between `window_start` and `as_of`, grouped by source. Undated and flagged sources are never found.
3. **Merge.** Fuse the interests' rankings (RRF), keep one source per story, keep a minimum per interest, and drop everything in `exclude`.
4. **Hand to the writer.** A fixed list of source ids, so the writer can't cite anything retrieval didn't choose.

## Still open

- Reranking: shared per interest, a non-LLM reranker, or none.
- Location as a soft boost, and keyword search for acronyms.
- Whether the position becomes a query, and when two interests count as the same.

Retrieval is cheap next to writing: about 1.5 ms per search on the sample. The target is about 700 searches a second at peak.
