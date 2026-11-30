"""How many sources each step of an Index run took in and let through, and how long it took.

It is for the run's logs only. The Run record holds the counts that are kept.
"""

import math
import time
from collections.abc import Iterator
from contextlib import contextmanager
from dataclasses import dataclass

REPORTS_PER_RUN = 10
"""How many progress lines a run logs, whatever its size: about one per 10%."""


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
        self.add(step, taken=1, passed=int(passed))

    def add(self, step: str, *, taken: int, passed: int) -> None:
        """Many sources went into the step at once, and `passed` came out."""
        tally = self._tallies[step]
        tally.taken += taken
        tally.passed += passed

    def table(self) -> Iterator[str]:
        """A header, then one row per step, in columns that line up."""
        name = max(len(step) for step in self._tallies)
        number = max([3, *(len(str(tally.taken)) for tally in self._tallies.values())])
        seconds = {
            step: f"{tally.seconds:.2f}s" for step, tally in self._tallies.items()
        }
        time_width = max([4, *(len(text) for text in seconds.values())])
        yield f"{'':<{name}}  {'in':>{number}}  {'out':>{number}}  {'time':>{time_width}}"
        for step, tally in self._tallies.items():
            yield (
                f"{step:<{name}}  {tally.taken:>{number}}  {tally.passed:>{number}}"
                f"  {seconds[step]:>{time_width}}"
            )


class ProgressReports:
    """Says when a run has done another tenth of its sources, so big runs log the same few lines."""

    def __init__(self, total: int) -> None:
        self._every = max(1, math.ceil(total / REPORTS_PER_RUN))
        self._total = total
        self._next = self._every

    def due(self, done: int) -> bool:
        """True once per tenth of the sources, and when the last one is done."""
        if done < self._next and done != self._total:
            return False
        while self._next <= done:
            self._next += self._every
        return True
