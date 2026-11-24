"""How a failing source is tried again across runs (I9, decision 25).

A temporary failure (a timeout, a rate limit, a server error, an LLM answer that
didn't parse) is not the source's fault, so a later run tries again, waiting
longer after each attempt. After the last attempt the source is `dead`: it is
left alone until whatever broke is fixed and someone runs
`brief index --retry-dead`.

A failed source is kept here with the version that failed, apart from the Source
records, for two reasons. A failure decides nothing about the page, so it has no
place in the record of the version that is indexed. And the loader gives each run
only what is new, so a version that isn't kept would never be seen again.

Retries within a single call belong to the component making it (ADR 0007).
"""

from dataclasses import dataclass, replace
from datetime import date, timedelta
from typing import Protocol

from rag.index.models import RawSource
from rag.models import DEAD, Status


@dataclass(frozen=True, slots=True)
class FailedSource:
    """A source whose last attempt didn't finish, and the version to try again."""

    source_id: str
    raw: RawSource
    """The newest version loaded, since the latest wins (ADR 0002)."""
    attempts: int
    """How many attempts have failed since the last success, or since `--retry-dead`."""
    reason: str
    """Why the last one failed: a `FailureReason`, or the reason a check gave."""
    retry_after: date | None
    """The earliest as-of date that may try again, or None when no attempt is left."""
    loaded_on: date
    """The as-of date `raw` was first loaded on, which the source expires by."""

    @property
    def status(self) -> Status:
        """What a run reports for a source it leaves alone."""
        return DEAD if self.retry_after is None else Status("failed", self.reason)

    def due(self, as_of: date) -> bool:
        """Whether a run on this as-of date may try the source again."""
        return self.retry_after is not None and as_of >= self.retry_after


@dataclass(frozen=True, slots=True)
class RetryPolicy:
    """How many attempts a source gets, and how long it waits for each one."""

    max_attempts: int = 3
    """Attempts before the source is given up on as dead."""
    first_delay_days: int = 1
    """How long to wait after the first failure. Each later wait doubles it."""

    def after_failing(
        self,
        previous: FailedSource | None,
        *,
        source_id: str,
        raw: RawSource,
        reason: str,
        as_of: date,
    ) -> FailedSource:
        """What to keep after one more failed attempt, on this version of the source."""
        attempts = (previous.attempts if previous is not None else 0) + 1
        delay = timedelta(days=self.first_delay_days * 2 ** (attempts - 1))
        loaded_on = as_of
        if previous is not None and previous.raw == raw:
            loaded_on = previous.loaded_on
        return FailedSource(
            source_id=source_id,
            raw=raw,
            attempts=attempts,
            reason=reason,
            retry_after=None if attempts >= self.max_attempts else as_of + delay,
            loaded_on=loaded_on,
        )


class FailedSourceStore(Protocol):
    """The failed and dead sources. No method reads them all at once."""

    def get(self, source_id: str) -> FailedSource | None: ...

    def upsert(self, failed: FailedSource) -> None:
        """Save the failed source, replacing any saved one with the same source id."""
        ...

    def remove(self, source_id: str) -> None:
        """Forget that the source failed. Nothing happens if it hadn't."""
        ...

    def due(self, as_of: date, *, after: str, limit: int) -> list[FailedSource]:
        """The next failed sources that may be tried again, in the order of their ids.

        At most `limit` of them, all with an id greater than `after`. A dead
        source is never due.
        """
        ...

    def requeue_dead(self) -> int:
        """Make every dead source due from its `loaded_on`, with all its attempts back.

        Returns how many there were. That is a date every later run has passed,
        whatever its clock, and it doesn't change, so a source that is re-queued
        still expires when it would have.
        """
        ...

    def remove_loaded_before(self, day: date) -> int:
        """Remove every source whose version was loaded before this day, and return how many."""
        ...


class InMemoryFailedSourceStore:
    """Offline fake. Its contents live only as long as the process."""

    def __init__(self) -> None:
        self._by_id: dict[str, FailedSource] = {}

    def get(self, source_id: str) -> FailedSource | None:
        return self._by_id.get(source_id)

    def upsert(self, failed: FailedSource) -> None:
        self._by_id[failed.source_id] = failed

    def remove(self, source_id: str) -> None:
        self._by_id.pop(source_id, None)

    def due(self, as_of: date, *, after: str, limit: int) -> list[FailedSource]:
        found = [f for f in self._by_id.values() if f.due(as_of)]
        found.sort(key=lambda failed: failed.source_id)
        return [f for f in found if f.source_id > after][:limit]

    def requeue_dead(self) -> int:
        dead = [f for f in self._by_id.values() if f.status == DEAD]
        for failed in dead:
            self.upsert(replace(failed, attempts=0, retry_after=failed.loaded_on))
        return len(dead)

    def remove_loaded_before(self, day: date) -> int:
        expired = [f for f in self._by_id.values() if f.loaded_on < day]
        for failed in expired:
            self.remove(failed.source_id)
        return len(expired)
