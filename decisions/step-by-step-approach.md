# Step-by-step approach

What I did, in order, and why. Slim on purpose: the detail is in the linked documents.

## 0. Before: morning-brief (v1)

- Built a news-briefing RAG system for a take-home brief: personalised Markdown briefings from scraped web sources, served by FastAPI, with a React UI.
- That code is the base of morning-radio.

## 1. Restart as morning-radio (2 Dec 2026)

- Changed the scope: a personalised morning **show** of facts on each listener's interests. By default it is a spoken **radio script**, and the written briefing is kept as a second format.
- Kept dates as an option: each listener chooses **recent** (a date window, like the old briefing) or **timeless** (fun facts).
- First source: Wikipedia. Rule: nothing but its source connector may know that ([requirements.md](requirements.md)).
- Kept the code and its structure as the starting point: Index, Generate, the FastAPI app and the React UI. Tagged the state before the restart as `morning-brief-v1`.
- Replaced the news-briefing requirements (the old list is kept as [morning-brief-requirements.md](morning-brief-requirements.md), since older docs cite it). Kept the docs and decisions that explain the code (`docs/`, ADRs, the rest of `decisions/`) until each epic changes it.
- Wrote what the product is and the epics in build order ([requirements.md](requirements.md)), and a glossary ([CONTEXT.md](../CONTEXT.md)).
- Added a design-review rule (R9): no source-specific code outside its connector.
- Removed everything that framed the project as a take-home task (the requirements-status page, the unbuilt testing skill), apart from this guide.
- Slimmed the docs: the guides in `docs/` went from about 18,000 words to about 4,000 (ADRs unchanged), keeping the rules and decisions and dropping what the code, tests and ADRs already say. Removed the design-review docs, the deployment example, the demo's fresh-sources plan and the old known-gaps list.
- Folded the brief (`task.md`) into [requirements.md](requirements.md), and removed the Index and Generate plans from `decisions/`, since the code, `docs/` and the ADRs now hold what was settled.
- Wrote [ADR 0008](../docs/adr/0008-connector-gives-the-source-id.md) (each connector gives its sources a stable key) and [ADR 0009](../docs/adr/0009-freshness-decides-the-date-rules.md) (date rules apply only to time-bound sources), which adapt the news-specific ADRs to the new scope.

## 2. Grilled the requirements (2 Dec 2026)

- Framed it as a portfolio project for one household that shows a good approach to scale, run with Docker Compose on a home machine and moved to the cheapest cloud host later.
- Decided: index only the household's interests; extract facts at index time and share them; add an RSS connector for recent shows; a weekly cadence from env plus a "make my show now" button; text to speech as the last v1 epic.
- Kept the epic list (now 11) and moved it to a new Linear project. Smaller questions stay open in [requirements.md](requirements.md) until their epic.

## 3. Planned evaluation (2 Dec 2026)

- Added evaluation as epic 12: offline scores per stage (retrieval, grounding, fact extraction) and for the whole show, plus cost and latency, all run from one shared harness in one place, with one result row per run.
- Ranked what matters most: retrieval recall per interest and grounding of the written show.
- Added listener feedback (rating a show and its segments) as a second source of evidence next to the labelled set.
- Chose to store results as data first, then show them in self-hosted Langfuse; a custom eval page only as portfolio polish.
- Split the epic into Linear tickets (MIC-64 to MIC-74). The retrieval eval gets its own grilling before it is built.

## 4. A walkthrough to run the pipeline step by step (2 Dec 2026)

- Wanted a simple way to run each stage on its own, look at what it gave, and explain the project to someone. No CLI, saved stage outputs or annotations: those can come back with evaluation.
- Replaced the 13 per-step notebooks with one per pipeline ([index.ipynb](../rag/notebooks/index.ipynb), [generate.ipynb](../rag/notebooks/generate.ipynb)). Each step has a short note, a call to the real component, and a table or plot of what it gave.
- Made the input editable in the first cell (a few short sources, and a profile for Generate), in memory, with no services needed. `REAL_MODELS` picks OpenAI or the offline stand-ins.
- Three plots only: chunk lengths, a 2-D map of the embeddings with the interests as stars, and each interest's scores against the cut-off.
- The notebook test now only checks that both notebooks run offline, so editing the input never breaks CI.

## 5. Grilled the retrieval eval (3 Dec 2026)

- Scored at two levels: recall on sources (stable labels, LLM-suggested and checked by hand; missing a few is fine), precision on facts (graded 0/1/2 plus hard negatives by an LLM judge on each run, with about 10 spot-checks).
- Each run builds a fresh index with the components under test, then retrieves. k follows what the writer is given; source recall at 30.
- Metrics: precision, on-target share, hard-negative leaks, source recall, coverage of interests, window violations, and size (facts per show and per interest).
- No pass marks: the scores are a guide to read as a trend, and some noise between runs is accepted (judge at temperature 0, its version recorded).
- Runs by hand on the home machine and pushes to Langfuse; CI tests the metrics on fakes only. Dev and test sets split by interest.
- The eval only measures; improving retrieval is its own issue, with a before and after from this eval.
- Sharpened **segment** in the glossary: one part of a show that tells a short story, like a podcast.
- Kept the shared harness (MIC-65) simple: a top-level `rag/eval/` package whose one-off run prints the scores and the stage's output, with no stored results and no failing cases. The result is returned as a value, so a results store or a push to Langfuse can be added later without changing the runner. LLM-judge metrics share one swappable judge interface. An adapter runs the whole labelled set, and a metric scores the whole set, so setup once per run and scores across interests fit the same shape.
- Built the harness test-first: `uv run python -m eval <name>` runs an eval and prints its report, with a toy eval in the tests and no real eval registered until the retrieval eval (MIC-67).
- Wrote the eval interests (MIC-66, the "now" step): 33 sample profiles over the nine kinds of edge case, each with its intended meaning, the wrong meanings to treat as hard negatives, and a dev/test split by interest. No labels yet: sources and facts wait for Epics 2-4. A made-up labelled example shows the shape the retrieval eval will read.
- Settled what relevant means while picking Wikipedia articles for each interest: related topics are welcome (grade 1), and only a wrong meaning of the word, or drift to a different subject under the same name or place, is a hard negative. So an interest no source covers may still get related facts; only a made-up one expects an empty show.
- Dropped the job (position) from the eval profiles: a show is a small podcast for anyone, not a work briefing. It stays optional in the eval's profile. The two cases that used a job to pick a word's meaning now use a second interest instead (python with data visualisation, mercury with stargazing).
- Shows should feel anecdotal and teach a fan something new: source picks favour story-sized articles (one event, person or invention) over overviews, and the retrieval eval's judge will tag facts a fan already knows ("WW2 was 1939-1945") as common knowledge, reported as a share, alongside the hard-negative tag.
- Agreed how the judge is asked: no vague "how interesting is this?", but narrow rubrics with a score each (relevance, common knowledge, anecdote), spot-checked by a person. If the index ever filters with an LLM, the eval judges with a different model or prompt, so the pipeline never marks its own homework.
- Picked and graded Wikipedia sources for all 33 eval cases by hand, a few at a time (531 articles, 959 labels), checking every title against the Wikipedia API first. Mixed profiles tag each source with its interest; recent-show cases reuse the timeless lists, since every source is outside their window. Fetching them waits for the Wikipedia connector (Epic 2).
- Fetched the text of all 531 eval sources with a one-off script (MIC-75), so the retrieval eval can run before the Wikipedia connector exists. It writes the JSON loader's format with each article's revision and CC BY-SA licence, paces itself, and resumes after a stop. It now also reports disambiguation pages: two picks turned out to be "may refer to" pages and were replaced with the article meant. The script stays local and git-ignored, so no Wikipedia-specific code is committed outside a connector; Epic 2's connector can fetch the same pinned revisions.
- Kept the fetched source text (`sources.json`, 15 MB) as plain JSON in git rather than git LFS: it's a demo project, the file is well under GitHub's limits, and it's rarely re-fetched.
