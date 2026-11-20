# Generate pipeline: requirements and open decisions

The Generate pipeline takes a user's profile, finds the most relevant recent sources in the index, and has the LLM write a one-page Markdown briefing that cites them. Briefings are generated ahead of time and saved to the app's database, and the API only reads them. For now it runs as `brief generate --all`. At scale it becomes a scheduled job that fans out to all users.

It depends on the [Index pipeline](index-pipeline.md) having filled the store. The options behind each proposal, with sources, are in [rag-pipeline-options.md](rag-pipeline-options.md), including its "Designing for scale" section. Where the pipelines run is covered in [process-layout-options.md](process-layout-options.md).

## Size: design for scale, not for the sample

The two profiles in the task are the first users, not the target. The pipeline must serve many users, each with their own free-text interests, every morning.

The target is decision 1 below: 1,000,000 users. [rag-pipeline-options.md](rag-pipeline-options.md) worked through an example of 10,000 users, where briefings cost about $150–200 a day (half that through the Batch API) and take about 56 hours of LLM time a day. At the target both are about 100 times larger, roughly $20,000 a day and over 5,000 hours of LLM time. That means:

- **Retrieval runs per user.** Each user's interests are searched for that user, one query per interest. At the design target (1,000,000 users with about 5 interests) that is about 5M vector searches a day, which the Index store is sized for ([index-pipeline.md](index-pipeline.md)). Everything that doesn't depend on the user still happens once per source in the Index pipeline.
- **Generation runs in parallel.** Either many workers with a concurrency limit, or the Batch API overnight.

## Input and output

**Input:**

- A **Profile**: position, interests (free text the user types, such as "telemedicine") and location.
- `as_of`: the date the briefing is written for.
- `window_start`: the oldest publish date allowed. The caller sets it. For now it is always `as_of − 1 month`. Once cadence is built, it becomes the end of the user's last briefing, and it is never earlier than `as_of − 1 month`.
- `exclude`: sources and stories this user has already been sent (source ids and cluster ids). For now it is always empty. Once cadence is built, it comes from the user's **Briefing history**.
- The index: the Source and Chunk store built by the Index pipeline.
- A run config: models, prompt version, retrieval settings.

**Output:** a **Briefing** containing:

- `markdown`: the one-page briefing, with numbered citations and a Sources list.
- `citations`: for each number, the source's id, URL, title and published date.
- A snapshot of the profile it was built from.
- `as_of`, the run config, and usage: tokens, cost and time.

The pipeline returns the Briefing. The command or worker that runs it saves it, so the pipeline never touches the app's database. Saving writes one `briefing_citation` row per cited source: the user, the date, the citation number, and the source's id, URL, title, published date and cluster id ([data-model.md](../docs/data-model.md#citations-are-rows-not-just-links-in-the-markdown)). This lets the dashboard query citations and later serves as the Briefing history.

## Already decided

- Briefings are generated ahead of time. Users read stored briefings and never wait for one to be generated.
- The pipeline package never imports FastAPI or the app's database models.
- Every component sits behind an interface and can be swapped: embedder, store, reranker, LLM, renderer. Every module has tests, and they run offline.
- The LLM is GPT-5.6 luna (`gpt-5.6-luna`). Embeddings come from an OpenAI model.
- Retrieval finds the information, and the LLM turns it into a formatted briefing.
- The first version runs as a command (B1). Workers or managed jobs (B3 or E) are loops around the same `generate` function.

## Measured timing

Measured once against the real API on 17 Nov 2026, with the Healthcare Policy Analyst profile:

| Step | Time |
|---|---|
| Embed 6 interest queries | 0.2–0.5 s |
| Search about 4,000 chunks | about 1.5 ms |
| Write the briefing with `gpt-5.6-luna` (8–20 sources) | 14–18 s |
| Optional LLM rerank or per-source summaries | about +4 s |

Writing the briefing is over 95% of the time, and the length of the briefing matters far more than the number of sources sent. Expect about 15–25 s and about $0.02 per briefing.

## Core requirements

- **G1 Fresh.** Only sources published between `window_start` and `as_of` are used, and `window_start` is never earlier than `as_of − 1 month`. Generate receives the window as input and never works it out itself. Retrieval applies this filter, and the final check verifies it again.
- **G2 Relevant.** Sources are chosen for the user's interests and role. Location shapes the choice.
- **G3 Every interest considered.** Each interest gets a fair chance of appearing. When there is no news for an interest, the briefing says so instead of filling the space with weaker items.
- **G4 Cited.** Every item cites at least one source. Every citation points to a source the writer was given, which is a real URL in the store and inside the date window. The briefing ends with a Sources list.
- **G5 Grounded.** The briefing contains only what the cited sources say. It uses no outside knowledge and invents nothing.
- **G6 One page of Markdown.** A short, readable morning briefing with a fixed structure and a length limit.
- **G7 Snapshot.** Each Briefing keeps the profile it was built from and the config that produced it.
- **G8 Checked before saving.** One check covers G1, G4 and G6. The testing skill and the evaluation dashboard reuse the same check.
- **G9 Per-source work is never repeated.** Cleaning, dating, summarising and embedding sources happen once, in Index. Retrieval runs per user, one query per interest. Whether reranking and a cache are still shared per interest is reopened (decisions 8, 11 and 25), because sharing them was designed for shared retrieval.
- **G10 Runs in parallel and recovers.** Generation for all users fans out with a concurrency limit, stays within OpenAI's rate limits, and retries failures. Each job is keyed by user and `as_of`, so a retry never produces two briefings for the same morning. One failed user never blocks the others.
- **G11 Swappable and tested offline.** Every stage works with fakes: a fake embedder, an in-memory store, and an LLM that returns canned responses.
- **G12 Logged.** Each run records the candidates retrieved, their scores, the sources selected, the prompt version, tokens, cost and time, for the dashboard.
- **G13 No repeats (hooks now, behaviour later).** A user is never sent the same source twice. The per-user merge step owns this, so the rule stays in one place whether or not any retrieval work ends up shared between users (G9). The first version only builds the hooks, so the later epic adds code without changing existing code:
  - `generate` takes `window_start` and `exclude` as inputs (G1).
  - The merge step drops every source in `exclude`, or in an excluded cluster, before it chooses sources. A test shows that an excluded source is never selected.
  - Citations are saved as `briefing_citation` rows.

  The full behaviour (cadence, a `BriefingHistory` interface, and working out `window_start` from the last briefing) is the later "Cadence and no repeats" epic. See [Cadence and repeats](#cadence-and-repeats) below.

## Still to define

Each item gives the research's proposal, which is not yet a decision.

### Scale and schedule

1. **The target.** Users and interests are set: 1,000,000 users with about 5 interests each, retrieved per user. Still open: when briefings must be ready (for example by 06:00 in each user's time zone).
2. **The schedule and cut-off.** When the daily run starts, which sources it includes (for example everything indexed by midnight), and how time zones are handled.
3. **Parallel calls or the Batch API.** Many parallel workers finish in minutes but need high rate limits. The Batch API is about half the cost, but returns within 24 hours, so it needs an early cut-off.

### Inputs

4. **`as_of`.** For the sample it is 6 May 2025, as the brief says, or the newest date found in the sources. In production it is the run date. Decide which applies to the demo.
5. **What counts as a user's interests.** Only the interests field, or also the position (for example "Healthcare Policy Analyst" as an extra query)?
6. **Normalising interests.** Proposal: map each free-text interest to a shared list of interests, by embedding it and grouping close matches, so users with the same interest share retrieval. Decide how close counts as the same, and whether users see the normalised name.

### Retrieval

7. **How queries are built.** Proposal: one query per normalised interest. A single embedding of the whole profile blurs several topics together. Having the LLM write a sample article to search with (HyDE) is a later experiment.
8. **Caching per interest. Reopened:** retrieval now runs per user, so a shared cache of ranked sources may no longer apply. What is still worth caching is each interest's query embedding. Original proposal: Proposal: cache each interest's ranked sources for the day. Decide what goes into the cache key (interest, `as_of`, region) and when the cache is cleared.
9. **How results from different interests are merged.** Proposal: merge the per-interest rankings with Reciprocal Rank Fusion (RRF), group chunks by source, remove near-duplicates, and set a minimum per interest so that no interest disappears.
10. **Location.** Proposal: a soft boost, not a filter, since a London founder still needs US funding news. Each Source has one or more regions as ISO country codes plus `EU` and `GLOBAL` (Index decision 19), and the profile's location is mapped to the same codes (London → `GB`).
11. **Reranking. Reopened:** with per-user retrieval, reranking per user would mean about 5M extra LLM calls a day at the target, against a few thousand when shared per interest, plus about 4 s for every user. Options: keep reranking shared per normalised interest and filter each user's results to it, use a non-LLM reranker, or skip reranking. Original proposal: Proposal: an LLM scores the top ~30 candidates for each interest, by their summaries, once per day, and every user with that interest shares the result. Reranking per user would add about 4 s and the cost of a call for every user. The alternatives are no reranking, or a local cross-encoder model, which depends on whether models from outside OpenAI are allowed.
12. **Keyword search.** Proposal: off at first. Combining keyword search with vector search should help with acronyms like CMS, FDA and SaaS, so it's an experiment for the dashboard.

### The briefing

13. **What "one page" means.** Proposal: 10–12 sources and about 600–900 words. Length decides how long generation takes and most of what it costs, at about 120–150 output tokens per second.
14. **Fully personal, or shared sections.** Proposal: one personal LLM call per user at first. If cost demands it, write each interest's section once a day and have the per-user call only select, personalise and assemble. That is cheaper, but each briefing is less personal.
15. **Layout.** Proposal: a headline, a 2–3 sentence summary of what matters today, then one section per interest that has news. Each item is 1–3 sentences plus a "why it matters to you" line.
16. **Output format.** Proposal: the LLM returns JSON that matches a schema, and code turns it into Markdown. Each item cites sources from a fixed list of the ids it was given, so it can't cite anything else.
17. **What the writer sees per source.** Proposal: title, site, date, the index-time summary and the best-matching chunks.
18. **Prompt and settings.** Tone, how the role is used, how prompt versions are tracked, and reasoning effort. The model barely used reasoning tokens at either default or `low` effort, so effort hardly changes the time.

### Failures and edge cases

19. **When the check fails.** Retry once with the errors fed back to the model, then save the briefing as failed with a reason? Or never save a briefing that fails the check?
20. **Too few fresh sources.** What happens if a profile has few relevant sources inside the window: a shorter briefing, an explicit "quiet day" note, or a lower relevance threshold?

### Evaluation

21. **How "relevant" and "grounded" are scored** for the dashboard: an LLM judge, a small set of hand-labelled sources, or both. At scale, score a sample of briefings each day, not all of them. Comparing `gpt-5.6-luna` with `gpt-6-luna` would be a useful experiment, but the brief asks for 5.6.

### Cadence and repeats

These belong to the later "Cadence and no repeats" epic. G13 describes the hooks that are built now.

22. **Cadence values.** Proposal: `daily`, `weekdays` and `weekly`, stored on the User with a timezone. This depends on the schedule (decision 2). Decide the default for a new user, and whether the API exposes cadence as a setting.
23. **Where the window starts.** Proposal: at the cut-off of the user's last **successful** briefing, and never earlier than `as_of − 1 month`. A failed run doesn't move this marker forward, so no sources are skipped. A user's first briefing gets the full month. A weekly user gets about 7 days of sources, so ranking has to be more selective.
24. **Repeated stories.** Excluding a source the user was already sent is simple. Coverage of the same story from a different site is harder. Proposal: start by excluding every cluster the user has already seen (this needs `cluster_id` from Index I8). Later, as a dashboard experiment, let a new source on a seen story through if it adds something, and tell the writer "previously covered: …" so it writes the item as an update.
25. **How deep the per-interest cache goes. Reopened** together with decision 8. Original proposal: Filtering out seen sources happens after the shared ranking, so each interest's cached list must be deeper than one briefing needs. Proposal: the top 50 instead of the top 30. Measure how often filtering leaves an interest short.
26. **How far back the history looks.** Proposal: the same 1-month limit as G1, since older sources can't be chosen anyway. That keeps the per-user lookup small at any scale.
27. **Prior work to read.** This is a known problem. The closest matches are the TREC Real-Time Summarization track (2016–17), which includes a daily email digest scenario, TAC Update Summarization (2008–09), the TREC Novelty track (2002–04), and Maximal Marginal Relevance (Carbonell & Goldstein, 1998). Feed systems call it "seen-item filtering".

## Out of scope for now

- Regenerating a briefing from the UI.
- Cadence and Briefing history: the later "Cadence and no repeats" epic. Its hooks (G13) are built now.
- Private user data such as calendars or documents.
- Streaming the briefing to the UI as it is written.
