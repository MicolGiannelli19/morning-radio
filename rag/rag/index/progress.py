"""How many sources each step of an Index run took in and let through, and how long it took.

It is for the run's logs only. The Run record holds the counts that are kept.
"""

import time
from collections.abc import Iterator
from contextlib import contextmanager
from dataclasses import dataclass


@dataclass(slots=True)
class StepTally:
    taken: int = 0
    passed: int = 0
    seconds: float = 0.0


class StepTallies:
    """One tally per step, kept in the order the steps are given."""

    def __init__(self, *steps: str) -> None:
        self._tallies = {step: StepTally() for step in steps}

    @contextmanager
    def timed(self, step: str) -> Iterator[None]:
        """Add the time the block takes to the step, even if it raises."""
        started = time.perf_counter()
        try:
            yield
        finally:
            self._tallies[step].seconds += time.perf_counter() - started

    def count(self, step: str, *, passed: bool) -> None:
        """One source went into the step, and `passed` says whether it came out."""
        tally = self._tallies[step]
        tally.taken += 1
        tally.passed += passed

    def lines(self) -> Iterator[str]:
        for step, tally in self._tallies.items():
            yield (
                f"{step}: {tally.taken} in, {tally.passed} out, {tally.seconds:.2f}s"
            )
