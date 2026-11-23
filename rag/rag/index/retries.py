"""How a failing source is tried again across runs (I9, decision 25).

A temporary failure — a timeout, a rate limit, a server error, an LLM answer
that didn't parse — is not the source's fault, so the source is tried again in
a later run. Each attempt waits longer than the one before, so a provider that
is down isn't hammered once a day by every source it failed. After the last
attempt the source is `dead`: it is left alone until someone has fixed what
broke and runs `brief index --retry-dead`.

Retries within a single call belong to the component making it (ADR 0007).
"""

from dataclasses import dataclass
from datetime import date, timedelta

from rag.models import Failure


@dataclass(frozen=True, slots=True)
class RetryPolicy:
    """How many attempts a source gets, and how long it waits for each one."""

    max_attempts: int = 3
    """Attempts before the source is given up on as dead."""
    first_delay_days: int = 1
    """How long to wait after the first failure. Each later wait doubles it."""

    def after_failing(
        self, previous: Failure | None, *, reason: str, as_of: date
    ) -> Failure:
        """The failure to record, given the one the source already carried, if any."""
        attempts = (previous.attempts if previous is not None else 0) + 1
        if attempts >= self.max_attempts:
            return Failure(attempts=attempts, reason=reason, retry_after=None)
        delay = self.first_delay_days * 2 ** (attempts - 1)
        return Failure(
            attempts=attempts, reason=reason, retry_after=as_of + timedelta(days=delay)
        )
