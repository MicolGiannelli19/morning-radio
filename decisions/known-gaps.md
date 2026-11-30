# Known gaps

What I know is missing or wrong, as of 24 November 2026. Each requirement and whether it was met is in [requirements-status.md](requirements-status.md). I built the simplest version of each step first, to get the whole flow running. Features that were never in scope are in [requirements.md](requirements.md#additional-features).

## Asked for in the task, not done

- **The testing skill** (the extension, Requirement 8).

## Missing from `main`, but in an open PR

Three drafts, parked so that the whole flow could run first. Their CI tests passed when they were last pushed, none has been run against OpenAI, and #19 and #16 now conflict with `main`.

| PR | Adds | Before it can be merged |
| --- | --- | --- |
| [#19](https://github.com/MicolGiannelli19/morning-brief/pull/19) (MIC-41) | Chunks split on headings and paragraphs, with overlap and the title. Undated sources rejected before they are embedded. Embedding token counts | Conflicts. CI's design review failed and needs re-running. A source it rejects as undated is skipped in later runs, so it can't be dated without indexing again |
| [#15](https://github.com/MicolGiannelli19/morning-brief/pull/15) (MIC-35) | A failed source is kept, retried after 1 and then 2 days, and given up on after 3 attempts. One bad source never stops a run | Merged with `main`: failed sources are kept in a `failed_source` table, and a refused OpenAI key stops the run instead of failing every source (#16 relies on it). Postgres and Qdrant errors still count as `unexpected_error` |
| [#16](https://github.com/MicolGiannelli19/morning-brief/pull/16) (MIC-38) | Moderation of every source, to reject or flag it | Conflicts. The thresholds are guesses, and calls aren't paced, so a low OpenAI rate limit would fail many sources |

#16 also calls the checks without the `as_of` date that `main` now needs. Git may merge that cleanly, and the tests then fail.

## Wrong in the output

Found by reading the first real run (`make demo`, with a key, sources as of 6 May 2025).

| Problem | Seen in that run | Likely fix |
| --- | --- | --- |
| **Stray source numbers.** The LLM writes its own source numbers in the text. The renderer then renumbers the links, so the two don't match | All 13 items of the founder's briefing, such as `(1, 5) [1] [2]`. None of the analyst's 14 | Tell the writer not to, and strip any that are left |
| **Too long.** The prompt asks for 600 to 900 words, and nothing enforces it | About 1,070 and 1,160 words, without the source list | Check the length before saving (G8) |
| **A wrong date.** Some pages show today's date above their own. The quote check passes, because that date really is in the text | An article of 2 May dated 6 May, the day the page was scraped | Give the LLM the URL, and have it prefer a byline date. Then measure by hand (MIC-45) |
| **Poor titles.** A PDF's scraped title is often its URL, so the source list shows only the site | `medrxiv.org` and `gao.gov` in the analyst's list | Have enrichment return a title |

The wrong date matters most: it could let an old source through the one-month limit.

## Simplified or not built: Index

| Step | Today | Missing | PR or ticket |
| --- | --- | --- | --- |
| Date | 101 of the 191 indexed sources have no date. They are embedded and stored, though search never returns them | Reject them before they are paid for, and look at whether some can be dated | [#19](https://github.com/MicolGiannelli19/morning-brief/pull/19), in part |
| Enrich | Summary, is it an article, injection flag, date | Regions and topics (always empty), language (always `en`), titles, token counts | None yet |
| Enrich | Direct calls, 8 at a time | The Batch API, at about half the cost | MIC-43 |
| Chunk | Cut every 3,200 characters, so words and sentences are split. Some chunks are tiny (13 of 941 are under 200 characters) | Split on headings and paragraphs, with overlap and the title in each chunk | [#19](https://github.com/MicolGiannelli19/morning-brief/pull/19) |
| Group | Every source is its own story | Grouping near-duplicates, so one story isn't told twice | MIC-42 |
| Clean | Generic line rules | Known leftovers, such as some link bars and links that aren't web links | MIC-49, 50, 52 |
| Checks | Moderation isn't built, and URL reputation records itself as skipped | Moderation, and a Web Risk key | [#16](https://github.com/MicolGiannelli19/morning-brief/pull/16) |
| Failures | A source whose LLM call fails isn't saved, and the run carries on | Retries with growing delays, and giving up after three | [#15](https://github.com/MicolGiannelli19/morning-brief/pull/15) |
| Upkeep | Nothing expires, and the stores aren't compared | Nightly expiry and reconcile, a backfill command, run metrics and alerts | MIC-36, 44, 39 |

## Simplified or not built: Generate

- **Search:** one query per interest. No reranking, keyword search, location boost or use of the person's position. Position and location only shape the writing.
- **The minimum similarity (0.3) is a guess.** It needs measuring.
- **Retrieval can't be inspected.** The chunks found, their scores and why each was dropped aren't saved (Requirement 13). Generate has no run record.
- **No check before saving (G8),** beyond dropping items that cite a source the writer wasn't given. Nothing checks that a cited source supports the claim.
- **No repeats:** the pipeline can exclude sources, but nothing passes them in, so two days' briefings can repeat (MIC-23, MIC-24).
- **No cache** shared between users with the same interest (MIC-47).

## Simplified or not built: the app

- **Login is a stub.** The API trusts an `X-User-Id` header, so it must not be deployed as it is.
- **Files, not a database,** hold profiles and briefings. The App DB is designed ([data-model.md](../docs/data-model.md#app-db-schema-decided-not-built-yet)), not built.
- **No scheduler.** Briefings are written when someone runs the command, one user at a time.
- **No paging, rate limits, structured logs, readiness check or deployment.** Each is listed with what would bring it in ([backend.md](../docs/backend.md#core-backend-decisions)).

## Not measured

- **Quality:** no scores for relevance, freshness, grounding or cost. The evaluation dashboard (Requirement 9) isn't built. The briefings have been read through, not scored.
- **Logs are for watching a run.** Each step's counts and times are logged, but not saved, structured or alerted on, and Generate has no run record.
- **LLM calls aren't recorded.** Prompts, answers, token counts and cost aren't saved, and OpenAI is told not to store them (`store=False`). I11 asks for token counts in the run record.
- **Scale:** designed for 1,000,000 users and 100,000 sources a day, but only run on 273 sources and two users.

## What I'd do next

1. Fix the stray numbers and the length, then the dates.
2. Build the testing skill.
3. Reject undated sources, and chunk properly ([#19](https://github.com/MicolGiannelli19/morning-brief/pull/19)).
4. Save what retrieval found, then measure quality, before changing how search works.
