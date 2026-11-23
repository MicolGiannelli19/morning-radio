from datetime import date

import pytest

from rag.index.checks import CheckServices
from rag.index.checks.after_date import StaleOnArrival, StaleOnArrivalSettings
from rag.models import CheckResult, Source

AS_OF = date(2025, 5, 6)


def check(max_age_months: int = 1) -> StaleOnArrival:
    settings = StaleOnArrivalSettings(enabled=True, max_age_months=max_age_months)
    return StaleOnArrival(settings, CheckServices())


def published(on: date | None) -> Source:
    return Source(
        id="s1",
        url="https://example.com/a",
        title="T",
        description="",
        raw_text="Text.",
        published_at=on,
        date_method=None if on is None else "url",
    )


def test_a_source_older_than_the_window_is_rejected() -> None:
    assert check().run_as_of(published(date(2025, 4, 5)), AS_OF) == CheckResult(
        "stale_on_arrival", "reject", "stale_on_arrival"
    )


@pytest.mark.parametrize("on", [date(2025, 4, 6), date(2025, 5, 6)])
def test_the_first_and_the_last_day_of_the_window_pass(on: date) -> None:
    assert check().run_as_of(published(on), AS_OF).verdict == "pass"


def test_a_source_the_rules_did_not_date_passes_so_the_llm_can_try() -> None:
    assert check().run_as_of(published(None), AS_OF).verdict == "pass"


@pytest.mark.parametrize(
    ("as_of", "first_day"),
    [
        (date(2025, 3, 31), date(2025, 2, 28)),
        (date(2024, 3, 31), date(2024, 2, 29)),
        (date(2025, 1, 15), date(2024, 12, 15)),
    ],
    ids=["a shorter month", "a leap year", "over the new year"],
)
def test_a_month_back_is_the_same_day_or_the_last_one_of_a_shorter_month(
    as_of: date, first_day: date
) -> None:
    day_before = date.fromordinal(first_day.toordinal() - 1)
    assert check().run_as_of(published(first_day), as_of).verdict == "pass"
    assert check().run_as_of(published(day_before), as_of).verdict == "reject"


def test_the_age_limit_is_a_setting() -> None:
    old = published(date(2025, 4, 5))
    assert check(max_age_months=2).run_as_of(old, AS_OF).verdict == "pass"
