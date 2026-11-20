"""The records Index writes and Generate reads: a Source and its vectors."""

from dataclasses import dataclass
from datetime import date
from typing import Literal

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
