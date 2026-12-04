One labelled set per eval, named after it: `<eval name>.json`, a list of cases.
Each eval says how to read its own cases. No listener details go in here.

- `interests.json`: the eval interests (MIC-66), each a sample profile tagged by the kind of edge case it tests, with the meaning the listener intended and a dev or test split. No labels yet. Read by `eval/interests.py`.
- `examples/retrieval.json`: a made-up example of the same cases once labelled, each with its graded sources (0, 1 or 2, plus a hard-negative tag). It shows what the labelling step will hand the retrieval eval (MIC-67); the source ids are invented, and no eval reads it.

The version of a set is the commit it was scored at, which every result records.
