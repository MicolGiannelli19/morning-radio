# Plan: fresh sources for the demo

A working plan, settled by grilling on 28 Nov 2026 and revised the next day. It follows the demo's second day (`day2_07-05-25.json`), which only re-uses the sample. This adds 51 real pages the task didn't provide, as a day 3, so the index can be shown growing from new data, and serving four very different people.

## Decisions

- **A demo file, not a collector.** No scraper or collector goes in the repo: scraping is thought about separately (requirement 10, "Web scraper", in [requirements-status.md](requirements-status.md)). The output is one file in exactly the sample's format, `{"reference_by_id": {uuid: {source_type, url, title, description, text}}}`.
- **Only I run it.** Made once, by a one-off script outside the repo. Reviewers see the results, not a step they must run.
- **The May 2025 story is kept.** The pages are from about 7 May 2025, so they sit in the same window as the sample.
- **Business sources, for a business tool.** The first try took general news (BBC News and Al Jazeera feeds, and GDELT's long tail), which was mostly politics and war. It was replaced by five groups, one or more per person:

  | Group | Sources | Pages |
  | --- | --- | --- |
  | Markets and business | BBC Business, CNBC, Yahoo Finance, Forbes, Fortune, World Economic Forum | 13 |
  | Tech and startups | TechCrunch, Sifted, City AM | 9 |
  | Health business and policy | STAT News, KFF Health News | 4 |
  | Football | BBC Sport, ESPN, The Guardian, 90min, Football London | 15 |
  | Data science and LLM research | Hugging Face Daily Papers, arXiv (cs.CL), Nature | 10 |

- **How news pages are found.** Feeds were rarely archived, but section pages were. The section page as the Wayback Machine saved it on 7 May gives the article links, and each article's own copy (saved 1–14 May) gives the text. Papers are arXiv abstract pages, fetched from arXiv because they don't change. Abstracts rather than full papers: only a source's first 15 chunks are searchable.
- **Text as the sample's scraper made it.** The whole page converted to Markdown, menus included. The cleaner removes the clutter, so the demo shows it working on pages it has never seen.
- **`url` is the original address,** never archive.org's: a source is identified by its URL ([ADR 0002](../docs/adr/0002-source-identity.md)), and citations link to the real page.
- **No `published_at`,** because the sample's format has none. Index dates these sources as it dates the sample: by URL, then text, then an LLM date backed by a quote.
- **`description`** is the page's own meta description.
- **Not political.** Pages on the Israel–Palestine, India–Pakistan or Ukraine wars, and pages with party politics in their title, were dropped by the script. Then, by reading the list, 6 more politically charged pages and 6 off-topic ones (personal-finance advice, F1, a podcast page) were removed. Policy news a healthcare policy analyst needs, such as FDA appointments and drug pricing, stays.
- **Committed.** The file is `sample-data/day3_08-05-25.json`, next to the task's file, so the whole demo runs from a clone.
- **Fetching:** a generic User-Agent with no personal details, a pause between requests, retries, timeouts, and a failed page skipped, never stopping the run. About 200 requests to archive.org, Hugging Face and arXiv.

## Running it as day 3

After `make demo` and day 2, this indexes it as of 8 May into the same stores:

```bash
make demo-index SOURCE=sample-data/day3_08-05-25.json AS_OF=2025-05-08
```

Indexing 51 sources and writing four briefings is paid.

## Out of scope

- A scraper or collector in the repo, and reading `published_at` from files.
- The testing skill, which comes next.
