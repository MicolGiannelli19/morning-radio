"""Where a run's as-of date comes from.

A run asks its `Clock` once and passes the as-of date through every stage, so
no stage reads the system date on its own (decision 2).
"""

from calendar import monthrange
from datetime import UTC, date, datetime, timedelta
from typing import Protocol


def one_month_before(day: date) -> date:
    """The same day a month earlier, or that month's last day if it is too short to have it."""
    year, month = (day.year, day.month - 1) if day.month > 1 else (day.year - 1, 12)
    return date(year, month, min(day.day, monthrange(year, month)[1]))


class Clock(Protocol):
    def as_of(self) -> date:
        """The as-of date: the date a run treats as today."""
        ...


class SystemClock:
    """Production: the real date, in UTC.

    The service is global, so the date must not depend on the timezone of the
    machine that runs it.
    """

    def as_of(self) -> date:
        return datetime.now(UTC).date()


class FixedClock:
    """Tests: always the same date."""

    def __init__(self, day: date) -> None:
        self._day = day

    def as_of(self) -> date:
        return self._day


class OffsetClock:
    """Another clock shifted by a fixed number of days.

    The demo uses it to move today back to the sample's newest date while still
    moving forward one day per real day.
    """

    def __init__(self, base: Clock, days: int) -> None:
        self._base = base
        self._offset = timedelta(days=days)

    @classmethod
    def landing_on(cls, target: date, *, starting: date, base: Clock) -> OffsetClock:
        """A clock that reads `target` on the real day `starting`, and moves on from there."""
        return cls(base, days=(target - starting).days)

    def as_of(self) -> date:
        return self._base.as_of() + self._offset
