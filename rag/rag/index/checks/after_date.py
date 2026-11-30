"""Checks on the date the rules found, before anything is paid for (decisions 16 and 26)."""

from calendar import monthrange
from datetime import date
from typing import ClassVar

from pydantic import PositiveInt

from rag.index.checks.base import AsOfCheck, CheckSettings, Hook, registry
from rag.models import CheckResult, Source


class StaleOnArrivalSettings(CheckSettings):
    max_age_months: PositiveInt


@registry.register
class StaleOnArrival(AsOfCheck[StaleOnArrivalSettings]):
    """Published before any window a briefing could use, so paying for it is a waste.

    A source with no date yet passes: the LLM may still find one.
    """

    name = "stale_on_arrival"
    hook: ClassVar[Hook] = "after_date"
    cost = "free"
    settings_type = StaleOnArrivalSettings

    def run_as_of(self, source: Source, as_of: date) -> CheckResult:
        oldest = _months_before(as_of, self.settings.max_age_months)
        if source.published_at is not None and source.published_at < oldest:
            return self.reject("stale_on_arrival")
        return self.passed()


def _months_before(day: date, months: int) -> date:
    """The same day of an earlier month, or the last day of a month too short to have it."""
    year, month = divmod(day.year * 12 + day.month - 1 - months, 12)
    return date(year, month + 1, min(day.day, monthrange(year, month + 1)[1]))
