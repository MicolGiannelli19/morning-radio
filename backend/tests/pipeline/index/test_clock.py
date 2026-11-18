from datetime import date

from pipeline.index.clock import Clock, FixedClock, OffsetClock, SystemClock


def test_fixed_clock_always_gives_its_date() -> None:
    clock: Clock = FixedClock(date(2025, 5, 6))
    assert clock.as_of() == date(2025, 5, 6)


def test_system_clock_gives_the_real_date() -> None:
    assert SystemClock().as_of() == date.today()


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
