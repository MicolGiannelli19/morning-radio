from datetime import date

import pytest

from rag.index.window import window_start


@pytest.mark.parametrize(
    ("as_of", "start"),
    [
        (date(2025, 5, 6), date(2025, 4, 6)),
        (date(2025, 1, 15), date(2024, 12, 15)),
        (date(2025, 3, 31), date(2025, 2, 28)),
        (date(2024, 3, 31), date(2024, 2, 29)),
    ],
)
def test_the_window_starts_on_the_same_day_a_month_before(
    as_of: date, start: date
) -> None:
    assert window_start(as_of) == start
