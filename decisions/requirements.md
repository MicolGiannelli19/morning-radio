# Requirements

What morning-radio is, and what has to be built, as epics in build order. The terms are in [CONTEXT.md](../CONTEXT.md). Older documents that cite "Requirement n" mean the morning-brief list, kept in [morning-brief-requirements.md](morning-brief-requirements.md).

## What it is

Each morning, every listener gets a short, personalised show about the things they care about. By default it is a radio script, read aloud in the voice of a friendly morning host.

- **Profile:** a few interests (for example "octopuses", "Roman history", "jazz piano"), optionally a location, a language and a show length, and two choices:
  - **Format:** a **radio script** (spoken, the default) or a **written briefing** (Markdown with numbered citations).
  - **Freshness:** **recent** (only sources published inside a date window, like a news briefing) or **timeless** (fun facts of any age).
- **The show:** facts that match the listener's interests and freshness, written up in their format. A radio script has an intro, one segment per fact or theme, transitions and a sign-off, at about 150 spoken words a minute. Both formats are written from the same selected facts, so a format only changes the writing step.
- **Traceable:** every fact points to its source. A radio script doesn't read URLs aloud: sources travel as data next to the text, and the host credits them aloud where the licence asks for it.
- **No repeats:** a listener never hears the same fact twice.
- **Sources:** Wikipedia first, mostly for timeless shows. Recent shows need dated sources, such as news, from a later connector. A source document carries its published date when it has one.
- **Not in v1:** audio (text to speech).

## Epics

The starting point is the morning-brief pipeline, which already runs end to end: Index (load → clean → date → enrich → chunk and embed → group → store), Generate (retrieve → write → render), and the FastAPI app with its React UI. Its structure stays. Each epic reshapes one part of it, and the tests stay green after each one.

1. **Profile choices.** Add format and freshness to the profile, with today's behaviour as written briefing + recent. Rename toward the new domain language where the change touches names.
2. **Source document and the Wikipedia connector.** Make the source document the only shape the pipeline accepts after load, with an id from its connector ([ADR 0008](../docs/adr/0008-connector-gives-the-source-id.md)) and a published date that may be missing. Build the Wikipedia connector as a new loader next to the JSON one. Its API, markup, licence (CC BY-SA attribution) and how its pages are picked all live inside it.
3. **Index for timeless sources.** The date checks and the one-month expiry apply only to sources meant for recent shows, so Wikipedia articles are kept ([ADR 0009](../docs/adr/0009-freshness-decides-the-date-rules.md)). Wikipedia-aware cleaning lives in the connector or behind the cleaner interface, not in the shared stages.
4. **Retrieve per listener.** One query per interest, ranked and spread across the listener's interests. Recent shows keep only sources dated inside their window, and timeless shows keep everything. Work for one interest can be shared by every listener who has it.
5. **Write the radio script.** A second writer and renderer next to the briefing ones. The LLM uses only the facts it was given, and returns the sources behind each segment as data next to the text.
6. **Check the show.** Before a show is saved: every segment points to sources it was given, a radio script reads out no URLs or Markdown, the length is close to the target, and a recent show cites nothing outside its window.
7. **No repeats.** The facts each listener has heard are recorded and left out of later shows.
8. **Written briefing as a format.** The existing briefing writer becomes the written-briefing format, fed by the same selected facts.
9. **Recent freshness for new sources.** The existing date rules and one-month window serve recent shows, once a dated connector exists (news or RSS).
10. **App.** The FastAPI backend and React UI serve shows in both formats, and let a listener set format and freshness.

### Later

- Audio, through a text-to-speech component behind its own interface.
- More connectors: news, RSS, podcast transcripts, books, a listener's own documents.
- Cadence: daily, weekdays or weekly shows.
- Evaluation: score shows on relevance, grounding, variety and cost.

## Constraints

- **Not built for Wikipedia.** Source-specific code lives only in its connector. Any new kind of source is one new connector.
- **Every component can be swapped**: connector, cleaner, chunker, embedding model, vector store, record store and LLM. Each has an interface, an offline fake and a contract test, so the whole pipeline runs in tests without the network.
- **Built for scale, not for the sample.** Thousands of listeners, thousands of distinct interests, a growing stream of sources. Nothing loads every source or listener into memory. Work per source happens once and is shared. Paid calls are batched.
- **Every module is tested.**
- **Grounded.** A show states only what its sources say: no invented facts, numbers or quotes.
- **No secrets or listener details in the repo**, which is treated as if it were public.

## Open decisions

- **Facts at index time or at generate time?** Extracting facts once per chunk while indexing makes them shared, easy to track for no-repeats and cheap per show. Picking them per show costs nothing at index time but pays per listener. Index time looks like the better fit for scale, once the extraction cost is measured.
- **Which Wikipedia articles to index?** A full dump, articles fetched when a new interest appears, or both. The choice stays inside the connector.
- **How far to rename?** Rename user and briefing to listener and show as each epic touches a module, or in one pass up front.
- **When do two interests count as the same?** For example "jazz" and "jazz music". This decides how much retrieval work listeners can share.
- **LLM and embedding provider.** No longer fixed to OpenAI. Choose by quality and cost per show.
- **How fresh is "recent"?** One fixed window, such as a month, or the listener's choice.
- **"On this day" segments?** Wikipedia's dated events could make a timeless show feel like today's.

## What the existing code already gives

Settled in morning-brief and kept ([docs/adr/](../docs/adr/)): Postgres for source records and Qdrant for vectors behind interfaces with contract tests; change detection by a hash of the cleaned text; source checks in their own package, free checks before paid steps; a per-user API under `/me`; LangChain only inside the interfaces. ADRs 0008 and 0009 adapt the news-specific parts (identity by URL, dating every source) to the new scope.
