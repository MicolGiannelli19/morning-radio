"""Index-only data: a raw source before any checks, and the record of a run.

The Source and vector records it produces are shared with Generate, in
`rag/models.py`.
"""

from dataclasses import dataclass, field
from datetime import date, datetime

from rag.models import DateMethod, Status

NO_DOMAIN = "(no domain)"
"""Where sources are counted when their URL names no site."""


@dataclass(frozen=True, slots=True)
class RawSource:
    """One web page as a `SourceLoader` delivers it, before anything is checked.

    `published_at` is a date the scraper read from the page's metadata, and
    `fetched_at` is when it was scraped. The sample file has neither.
    """

    ref_id: str
    url: str
    title: str
    description: str
    text: str
    source_type: str = ""
    published_at: date | None = None
    fetched_at: datetime | None = None


@dataclass(slots=True)
class RunCounts:
    """What happened to the sources of one run.

    `loaded` is what the loader gave, and `retried` is the failed sources this
    run tried again without the loader giving them. `statuses` counts each of
    them once, by the status it ended with, such as `rejected:unsafe_url`.
    `domains` splits the rejected and flagged ones by site, so a site that starts
    failing stands out (decision 28).
    `dated_by` counts the sources that reached dating, by how their date was
    found, with `undated` for those no method dated. `chunks` is how many chunks
    were embedded.
    """

    loaded: int = 0
    retried: int = 0
    statuses: dict[str, int] = field(default_factory=dict)
    domains: dict[str, dict[str, int]] = field(default_factory=dict)
    dated_by: dict[str, int] = field(default_factory=dict)
    chunks: int = 0

    def count_status(self, status: Status, *, domain: str) -> None:
        key = str(status)
        self.statuses[key] = self.statuses.get(key, 0) + 1
        if status.kind in ("rejected", "flagged"):
            by_domain = self.domains.setdefault(key, {})
            by_domain[domain or NO_DOMAIN] = by_domain.get(domain or NO_DOMAIN, 0) + 1

    def count_date_method(self, method: DateMethod | None) -> None:
        key = method or "undated"
        self.dated_by[key] = self.dated_by.get(key, 0) + 1


@dataclass(frozen=True, slots=True)
class Run:
    """One `brief index` run: its settings and counts. The CLI decides where it is saved."""

    id: str
    as_of: date
    config: dict[str, str]
    counts: RunCounts
    duration_seconds: float
