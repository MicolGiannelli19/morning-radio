One labelled set per eval, named after it: `<eval name>.json`, a list of cases.
Each eval says how to read its own cases. No listener details go in here.

- `interests.json`: the eval interests (MIC-66), each a sample profile tagged by the kind of edge case it tests, with the meaning the listener intended and a dev or test split. No labels yet. Read by `eval/interests.py`.
- `examples/retrieval.json`: a made-up example of the same cases once labelled, each with its graded sources (0, 1 or 2, plus a hard-negative tag). It shows what the labelling step will hand the retrieval eval (MIC-67); the source ids are invented, and no eval reads it.

The version of a set is the commit it was scored at, which every result records.

How sources are graded for an interest:

- **2**: about the interest itself.
- **1**: related, and welcome in the show (nature for someone into animals, R for a Python data analyst).
- **0**: unrelated.
- **Hard negative** (always 0): a wrong meaning of the word (Jaguar Cars for the animal), or drift to a different subject under the same name or place (modern Rome for Roman history).

When picking sources, favour story-sized articles (one event, person, animal or invention, such as Operation Mincemeat or Wojtek the bear) over overviews. A show is told in short stories, and those are what it needs to find. Keep a few overviews too.

Someone with an interest already knows its basics: a WW2 listener knows when the war happened. That is tested on facts, not sources, because one overview holds both the basics and the niche details. The retrieval eval's judge tags each fact a fan would already know as **common knowledge**, and the eval reports their share.

`source-candidates.json` holds the Wikipedia articles picked for each case and checked by hand, with these grades. In a case with several interests, each source names the interest it is graded for, so coverage can be scored per interest. A case for a recent show reuses the timeless list: every source is outside its window. Read by `load_source_candidates` in `eval/interests.py`.

`sources.json` holds the text of every candidate, in the format `JsonFileLoader` reads, so Index loads it unchanged. Each source keeps its URL, the revision it was fetched at and its CC BY-SA attribution. It was fetched once by `uv run python -m eval.fetch_sources`, which resumes after a stop and reports any title that is missing or a disambiguation page. The Wikipedia connector (Epic 2) replaces that script and fetches the same pinned revisions.
