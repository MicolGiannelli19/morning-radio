"""The records Index writes and Generate reads: a Source, its status and its vectors."""

from dataclasses import dataclass
from datetime import date
from typing import Literal

DateMethod = Literal["loader", "url", "text", "llm"]

StatusKind = Literal["indexed", "skipped", "rejected", "flagged", "failed", "dead"]

_KINDS_WITH_A_REASON: frozenset[StatusKind] = frozenset(
    {"rejected", "flagged", "failed"}
)


@dataclass(frozen=True, slots=True)
class Status:
    """Where a source ended up (decision 25). Written as `indexed` or `rejected:unsafe_url`.

    Rejected, flagged and failed always say why, and the other kinds never do.
    """

    kind: StatusKind
    reason: str = ""

    def __post_init__(self) -> None:
        if (self.kind in _KINDS_WITH_A_REASON) != bool(self.reason):
            raise ValueError(f"status {self.kind!r} with reason {self.reason!r}")

    def __str__(self) -> str:
        return f"{self.kind}:{self.reason}" if self.reason else self.kind

    @property
    def ends_processing(self) -> bool:
        """Whether the source goes no further. A flagged one is still indexed."""
        return self.kind != "flagged"


INDEXED = Status("indexed")
SKIPPED = Status("skipped")
DEAD = Status("dead")


@dataclass(frozen=True, slots=True)
class Failure:
    """The attempts to process a source that didn't finish (decision 25, I9).

    A source carries one of these from its first failed attempt until an attempt
    succeeds, which clears it. The attempts are counted so that a source which
    keeps failing is given up on as `dead` instead of being paid for every day.
    """

    attempts: int
    """How many attempts have failed since the last success."""
    reason: str
    """Why the last attempt failed: a `FailureReason`, or the name of a check that failed."""
    retry_after: date | None
    """The earliest as-of date that may try again, or None when no attempt is left."""

    def __post_init__(self) -> None:
        if self.attempts < 1 or not self.reason:
            raise ValueError(f"failure after {self.attempts} attempts: {self.reason!r}")

    @property
    def is_dead(self) -> bool:
        """Whether the source has been given up on, with no attempt left to make."""
        return self.retry_after is None

    @property
    def status(self) -> Status:
        """What a run reports for a source that is waiting or dead."""
        return DEAD if self.is_dead else Status("failed", self.reason)

    def due(self, as_of: date) -> bool:
        """Whether a run on this as-of date may try the source again."""
        return self.retry_after is not None and as_of >= self.retry_after


Verdict = Literal["pass", "reject", "flag", "fail", "skip"]
"""What one check says: `skip` means it could not run and has no opinion (ADR 0003)."""


@dataclass(frozen=True, slots=True)
class CheckResult:
    """What one check said about one source. Everything but a pass says why."""

    check: str
    verdict: Verdict
    reason: str = ""

    def __post_init__(self) -> None:
        if (self.verdict != "pass") != bool(self.reason):
            raise ValueError(f"verdict {self.verdict!r} with reason {self.reason!r}")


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
    # Checks: every result so far, and the status once something has decided it
    check_results: tuple[CheckResult, ...] = ()
    status: Status | None = None
    # The attempts that failed since the last success, if any are outstanding
    failure: Failure | None = None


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
    flagged: bool
    """Held back from briefings, so every search that feeds one must leave it out."""
