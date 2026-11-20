"""Index-only data: a raw source before any checks, and the record of a run.

The Source and vector records it produces are shared with Generate, in
`pipeline/models.py`.
"""

from dataclasses import dataclass, field
from datetime import date, datetime

from pipeline.models import DateMethod, Status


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

    `statuses` counts each loaded source once, by the status it ended with.
    `dated_by` counts the sources that reached dating, by how their date was
    found, with `undated` for those no method dated. `chunks` is how many chunks
    were embedded.
    """

    loaded: int = 0
    statuses: dict[str, int] = field(default_factory=dict)
    dated_by: dict[str, int] = field(default_factory=dict)
    chunks: int = 0

    def count_status(self, status: Status) -> None:
        self.statuses[status] = self.statuses.get(status, 0) + 1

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
