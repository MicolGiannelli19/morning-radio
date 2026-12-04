# Requirements

What morning-radio is, and what has to be built, as epics in build order. The terms are in [CONTEXT.md](../CONTEXT.md). Older documents that cite "Requirement n" mean the morning-brief list, kept in [morning-brief-requirements.md](morning-brief-requirements.md).

## What it is

On a set cadence (weekly for now), every listener gets a short, personalised show about the things they care about. By default it is a radio script, read aloud in the voice of a friendly morning host.

- **Profile:** a few interests (for example "octopuses", "Roman history", "jazz piano"), optionally a location, a language and a show length, and two choices:
  - **Format:** a **radio script** (spoken, the default) or a **written briefing** (Markdown with numbered citations).
  - **Freshness:** **recent** (only sources published inside a date window, like a news briefing) or **timeless** (fun facts of any age).
- **The show:** facts that match the listener's interests and freshness, written up in their format. A radio script has an intro, one segment per fact or theme, transitions and a sign-off, at about 150 spoken words a minute. Both formats are written from the same selected facts, so a format only changes the writing step.
- **Traceable:** every fact points to its source. A radio script doesn't read URLs aloud: sources travel as data next to the text, and the host credits them aloud where the licence asks for it.
- **No repeats:** a listener never hears the same fact twice.
- **Sources:** Wikipedia first, mostly for timeless shows. Recent shows need dated sources, such as news, from a later connector. A source document carries its published date when it has one.
- **Audio:** the radio script is turned into speech, as the last v1 epic.
- **Who it is for:** a portfolio project, run for one household. It is designed to show how it would scale to thousands of listeners, without having to run at that scale.
- **Where it runs:** a home machine with Docker Compose at first, then the cheapest cloud host. Secrets live in an uncommitted `.env`.

## Epics

The starting point is the morning-brief pipeline, which already runs end to end: Index (load → clean → date → enrich → chunk and embed → group → store), Generate (retrieve → write → render), and the FastAPI app with its React UI. Its structure stays. Each epic reshapes one part of it, and the tests stay green after each one.

1. **Profile choices.** Add format and freshness to the profile, with today's behaviour as written briefing + recent. Rename toward the new domain language where the change touches names.
2. **Source document and the Wikipedia connector.** Make the source document the only shape the pipeline accepts after load, with an id from its connector ([ADR 0008](../docs/adr/0008-connector-gives-the-source-id.md)) and a published date that may be missing. Build the Wikipedia connector as a new loader next to the JSON one. Its API, markup, licence (CC BY-SA attribution) and how its pages are picked all live inside it.
3. **Index for timeless sources.** The date checks and the one-month expiry apply only to sources meant for recent shows, so Wikipedia articles are kept ([ADR 0009](../docs/adr/0009-freshness-decides-the-date-rules.md)). Wikipedia-aware cleaning lives in the connector or behind the cleaner interface, not in the shared stages.
4. **Facts and retrieve per listener.** Facts are extracted from each chunk at index time, stored once and shared by every listener. Generate retrieves facts with one query per interest, ranked and spread across the listener's interests. Recent shows keep only facts from sources dated inside their window, and timeless shows keep everything. Work for one interest is shared by every listener who has it. Only articles for the household's interests are indexed.
5. **Write the radio script.** A second writer and renderer next to the briefing ones. The LLM uses only the facts it was given, and returns the sources behind each segment as data next to the text.
6. **Check the show.** Before a show is saved: every segment points to sources it was given, a radio script reads out no URLs or Markdown, the length is close to the target, and a recent show cites nothing outside its window.
7. **No repeats.** The facts each listener has heard are recorded and left out of later shows.
8. **Written briefing as a format.** The existing briefing writer becomes the written-briefing format, fed by the same selected facts.
9. **RSS connector and recent freshness.** A small connector that fetches dated sources from the internet (RSS or similar). The existing date rules serve recent shows from it.
10. **App and cadence.** The FastAPI backend and React UI serve shows in both formats, and let a listener set format and freshness. A scheduled run on a cadence set in environment variables (weekly for now, the same for everyone) indexes the interests and makes every listener's show, and a "make my show now" button makes one on demand.
11. **Audio.** A text-to-speech component behind its own interface, with an offline fake and a contract test, turns a radio script into audio.
12. **Evaluation.** Score the pipeline offline, so a change to any component is judged by numbers. Every eval lives in one place and runs through one shared harness: load a labelled set, put it through a stage's interface, score it, and store one record per eval (date, commit, component settings, scores, failing cases). Evals, most important first: retrieval (recall and precision per interest, spread across interests), grounding of the written show, fact extraction, the whole show (compared side by side), and cost and latency per stage. **Listener feedback** is a second source of evidence next to the labelled set: a listener can rate a show and its segments, with an optional reason, and that feedback is stored against the facts and sources behind each segment, so it can be scored like any other eval and fed back into the labelled set. The records are shown in Langfuse (self-hosted), and later on an eval page in the UI. Each eval lands right after the epic that builds the stage it measures; the retrieval eval is grilled on its own first. Separate from epic 6, which blocks bad shows before they are saved.

### Later

- More connectors: news, podcast transcripts, books, a listener's own documents.
- Cadence per listener, in their own timezone.
- A cloud host.
- Languages other than English.
- "On this day" segments, from Wikipedia's dated events.
- Use listener feedback to change what a listener gets (ranking, interests), not only to score the pipeline.

## Constraints

- **Not built for Wikipedia.** Source-specific code lives only in its connector. Any new kind of source is one new connector.
- **Every component can be swapped**: connector, cleaner, chunker, embedding model, vector store, record store and LLM. Each has an interface, an offline fake and a contract test, so the whole pipeline runs in tests without the network.
- **Built for scale, not for the sample.** Thousands of listeners, thousands of distinct interests, a growing stream of sources. Nothing loads every source or listener into memory. Work per source happens once and is shared. Paid calls are batched.
- **Every module is tested.**
- **Grounded.** A show states only what its sources say: no invented facts, numbers or quotes.
- **No secrets or listener details in the repo**, which is treated as if it were public.

## Open decisions

Each is settled inside the epic that needs it. The suggestion is where the grilling of 2 Dec 2026 left it.

| Question | Suggestion | Epic |
|---|---|---|
| When do two interests count as the same ("jazz" and "jazz music")? | A shared interest record each listener's interest points to, matched by normalised text | 4 |
| What does the RSS connector fetch? | A fixed feed list in config, kept only where an entry matches an interest, full page fetched | 9 |
| How long is the window for recent shows? | The cadence (7 days when weekly), capped at one month | 9 |
| What do location and language do? | Location matches regions and sets the host's greeting; English only, language field dropped | 1 |
| How is show length chosen? | Fixed choices: 3, 5 or 10 minutes, default 5 | 1 |
| Rename user and briefing to listener and show now or as each epic touches them? | One pass at the start | 1 |
| Does the index store ready-written segments (heavy work once per source, shared) or only facts (heavy writing per listener at show time)? | Ready-written segments, with the facts and sources under each kept for citations and grounding; per listener, only pick them and write the host's lines around them | 4 |
| LLM and embedding provider? | The cheapest that passes the grounding checks; measure extraction cost | 4, 5 |
| Text-to-speech provider? | The cheapest with a natural voice | 11 |
| How is retrieval scored (relevance labels, k, facts or chunks, spread)? | Settled 3 Dec 2026: recall on sources, precision on facts graded by an LLM judge, scores as a guide with no pass marks (MIC-67) | 12 |
| What can a listener rate, and how? | Thumbs up or down per segment and per show, optional reason | 12 |

## What the existing code already gives

Settled in morning-brief and kept ([docs/adr/](../docs/adr/)): Postgres for source records and Qdrant for vectors behind interfaces with contract tests; change detection by a hash of the cleaned text; source checks in their own package, free checks before paid steps; a per-user API under `/me`; LangChain only inside the interfaces. ADRs 0008 and 0009 adapt the news-specific parts (identity by URL, dating every source) to the new scope.
