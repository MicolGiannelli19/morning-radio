# Were the requirements met?

As of 24 November 2026, after the first real run. What is missing from each, and the open PRs that add some of it, is in [known-gaps.md](known-gaps.md).

I had never specifically built a RAG pipeline before this task, and it has been an incredibly interesting experience.

**Met:** built, and seen working or tested. **Partly:** it works, with something missing. **Not done:** not on `main`.

## The task

| Asked for ([task.md](../task.md)) | Status | Evidence, or what is missing |
| --- | --- | --- |
| GPT-5.6 luna and an OpenAI embedding model | Met | `gpt-5.6-luna` and `text-embedding-3-small` |
| FastAPI backend | Met | |
| A frontend | Met | React, kept minimal |
| Content relevant to the person's interests | Met | Every interest of both people has a section, and the two briefings are clearly different. Read through, not scored |
| Nothing more than a month older than 6 May 2025 | Met | The sources cited are dated 10 April to 6 May. Dates can be wrong: one article of 2 May is dated 6 May, still inside the month |
| Markdown response | Met | |
| Reference sources | Met | All 27 items link to a source. The founder's also carry stray numbers |
| README with run instructions | Met | |
| Standard Python, no notebooks | Met | The notebooks are documentation, and the program doesn't use them |
| Private GitHub repository, shared | Partly | Private. Still to be shared |
| Extension: a testing skill | Not done | |

## My requirements

From [requirements.md](requirements.md).

| # | Requirement | Status | What is missing |
| --- | --- | --- | --- |
| 1 | Backend | Met | |
| 2 | UI, and who may see which data | Met | Login is a stub. One user can't read another's briefing, which is tested |
| 3 | Ingestion and cleaning | Partly | Moderation ([#16](https://github.com/MicolGiannelli19/morning-brief/pull/16)), URL reputation |
| 4 | Dates and filtering | Partly | About half the indexed sources have no date, and some dates are wrong |
| 5 | Store | Partly | Nothing is expired after a month |
| 6 | Ranking per profile | Partly | Interests are searched. Location and position only shape the writing |
| 7 | Briefing generation | Partly | Cited throughout, but too long, with stray numbers. Nothing checks each claim against its source |
| 8 | Testing skill | Not done | |
| 9 | Evaluation dashboard | Not done | My own addition |
| 10 | Web scraper | Not done | Optional. `SourceLoader` is where it plugs in |
| 11 | Private user data | Not done | Optional |
| 12 | No repeats | Partly | Stretch goal. Two of the three hooks are built: the window and the exclusion list. Citation rows aren't |
| 13 | See what was retrieved | Not done | Stretch goal |
| 14 | Delivery | Partly | Sharing the repo. README done, and 1,096 tests pass |

## The Index pipeline

From [index-pipeline.md](index-pipeline.md#core-requirements).

| # | Requirement | Status | What is missing |
| --- | --- | --- | --- |
| I1 | Load | Met | |
| I2 | Clean | Met | Some clutter is left |
| I3 | Date | Partly | Some dates are wrong |
| I4 | Chunk and embed | Partly | The chunker is a stand-in that cuts words in half ([#19](https://github.com/MicolGiannelli19/morning-brief/pull/19)) |
| I5 | Queryable at scale | Partly | Filters are indexed. Regions are empty, and speed isn't measured |
| I6 | Incremental and repeatable | Met | |
| I7 | Once per source | Met | |
| I8 | Near-duplicates | Not done | |
| I9 | One bad source doesn't stop the run | Partly | A failed LLM call doesn't stop it. Other errors can, and there are no retries in later runs ([#15](https://github.com/MicolGiannelli19/morning-brief/pull/15)) |
| I10 | Swappable and tested offline | Met | |
| I11 | Logged | Partly | Tokens and cost |
| I12 | Cost per source | Not measured | |
| I13 | Checked | Partly | Moderation ([#16](https://github.com/MicolGiannelli19/morning-brief/pull/16)), URL reputation |
| I14 | Bounded | Not done | Expiry |

## The Generate pipeline

From [generate-pipeline.md](generate-pipeline.md#core-requirements).

| # | Requirement | Status | What is missing |
| --- | --- | --- | --- |
| G1 | Fresh | Partly | Retrieval filters by the window, and checks it again on the record. The final check isn't built |
| G2 | Relevant | Partly | Role and location don't affect which sources are chosen |
| G3 | Every interest considered | Met | |
| G4 | Cited | Met | Apart from the stray numbers |
| G5 | Grounded | Partly | The writer is told to use only its sources. Nothing checks that it did |
| G6 | One page of Markdown | Partly | The length isn't enforced |
| G7 | Snapshot | Not done | Only the Markdown is saved, not the profile or config behind it |
| G8 | Checked before saving | Not done | |
| G9 | Per-source work is never repeated | Met | |
| G10 | Parallel, and recovers | Partly | One failed user doesn't block the others. Users are done one at a time, and a failed one isn't retried |
| G11 | Swappable and tested offline | Met | |
| G12 | Logged | Partly | Counts and times are logged, not saved. Candidates, scores, tokens and cost aren't recorded |
| G13 | No repeats (hooks) | Partly | Citation rows |
