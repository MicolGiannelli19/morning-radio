import time
from collections.abc import Iterator
from datetime import UTC, date, datetime

import pytest

from brief.clock import (
    Clock,
    FixedClock,
    OffsetClock,
    SystemClock,
    one_month_before,
)


@pytest.mark.parametrize(
    ("day", "before"),
    [
        (date(2025, 5, 6), date(2025, 4, 6)),
        (date(2025, 1, 15), date(2024, 12, 15)),
        (date(2025, 3, 31), date(2025, 2, 28)),
        (date(2024, 3, 31), date(2024, 2, 29)),
    ],
)
def test_a_month_before_is_the_same_day_or_the_last_there_is(
    day: date, before: date
) -> None:
    assert one_month_before(day) == before


def test_fixed_clock_always_gives_its_date() -> None:
    clock: Clock = FixedClock(date(2025, 5, 6))
    assert clock.as_of() == date(2025, 5, 6)


def test_system_clock_gives_the_real_date_in_utc() -> None:
    assert SystemClock().as_of() == datetime.now(UTC).date()


@pytest.fixture
def machine_timezone(monkeypatch: pytest.MonkeyPatch) -> Iterator[pytest.MonkeyPatch]:
    yield monkeypatch
    monkeypatch.undo()
    time.tzset()


def test_system_clock_ignores_the_timezone_of_the_machine(
    machine_timezone: pytest.MonkeyPatch,
) -> None:
    # 26 hours apart, so their local dates always differ, whatever the time is now.
    local_dates, as_of_dates = set(), set()
    for timezone in ("Pacific/Kiritimati", "Etc/GMT+12"):
        machine_timezone.setenv("TZ", timezone)
        time.tzset()
        local_dates.add(date.today())
        as_of_dates.add(SystemClock().as_of())

    assert len(local_dates) == 2
    assert len(as_of_dates) == 1


def test_demo_clock_lands_on_the_sample_date_on_its_first_day() -> None:
    real = FixedClock(date(2026, 11, 18))
    demo = OffsetClock.landing_on(
        date(2025, 5, 6), starting=date(2026, 11, 18), base=real
    )
    assert demo.as_of() == date(2025, 5, 6)


def test_demo_clock_moves_forward_one_day_per_real_day() -> None:
    next_day = FixedClock(date(2026, 11, 19))
    demo = OffsetClock.landing_on(
        date(2025, 5, 6), starting=date(2026, 11, 18), base=next_day
    )
    assert demo.as_of() == date(2025, 5, 7)


def test_offset_clock_shifts_its_base_by_whole_days() -> None:
    clock = OffsetClock(FixedClock(date(2025, 5, 10)), days=-4)
    assert clock.as_of() == date(2025, 5, 6)
