"""The data that flows through Index, from a raw source to a stored record."""

from dataclasses import dataclass, field
from datetime import date, datetime
from typing import Literal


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


DateMethod = Literal["loader", "url", "text", "llm"]

Status = Literal["indexed", "skipped"]
"""Where a source ended up. The checks issue adds rejected, flagged, failed and dead."""


@dataclass(frozen=True, slots=True)
class Source:
    """One web page, known by its normalised URL, filled in stage by stage.

    The same record is what `SourceRecordStore` keeps, so every field a later
    stage or check needs travels with it.
    """

    id: str
    url: str
    title: str
    description: str
    raw_text: str
    source_type: str = ""
    # Clean
    cleaned_text: str = ""
    content_hash: str = ""
    cleaner_version: str = ""
    # Date
    published_at: date | None = None
    date_method: DateMethod | None = None
    # Enrich
    summary: str = ""
    regions: tuple[str, ...] = ()
    topics: tuple[str, ...] = ()
    language: str = ""
    is_article: bool = True
    suspected_injection: bool = False
    enrich_prompt_version: str = ""
    # Embed and group
    embedding_model: str = ""
    cluster_id: str = ""
    is_primary: bool = False
    status: Status | None = None


VectorKind = Literal["chunk", "source"]
"""A chunk of the text, or the one title-and-summary vector per source used for grouping."""


@dataclass(frozen=True, slots=True)
class VectorRecord:
    """One vector in the store, with the fields searches filter on."""

    id: str
    source_id: str
    kind: VectorKind
    text: str
    vector: tuple[float, ...]
    embedding_model: str
    published_at: date | None
    regions: tuple[str, ...]
    language: str
    cluster_id: str
    is_primary: bool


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
