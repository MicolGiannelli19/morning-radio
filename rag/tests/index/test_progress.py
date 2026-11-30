import pytest

from rag.index.progress import ProgressReports, StepTallies


def test_the_table_lines_up_each_step_in_the_order_given() -> None:
    steps = StepTallies("load", "date")
    steps.count("date", passed=True)
    steps.add("load", taken=1200, passed=1150)

    assert list(steps.table()) == [
        "        in   out   time",
        "load  1200  1150  0.00s",
        "date     1     1  0.00s",
    ]


def test_time_adds_up_over_blocks_and_counts_one_that_raises(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    ticks = iter([0.0, 1.0, 10.0, 12.5])
    monkeypatch.setattr("time.perf_counter", lambda: next(ticks))
    steps = StepTallies("embed")

    with steps.timed("embed"):
        pass
    with pytest.raises(RuntimeError), steps.timed("embed"):
        raise RuntimeError

    assert list(steps.table())[1] == "embed    0    0  3.50s"


@pytest.mark.parametrize(
    ("total", "done", "reported"),
    [
        (100, [*range(8, 97, 8), 100], [16, 24, 32, 40, 56, 64, 72, 80, 96, 100]),
        (100_000, range(8, 100_001, 8), [n * 10_000 for n in range(1, 11)]),
        (3, [3], [3]),  # Smaller than a tenth: only the end.
        (0, [], []),
    ],
)
def test_progress_is_due_about_once_per_tenth_and_at_the_end(
    total: int, done: list[int] | range, reported: list[int]
) -> None:
    reports = ProgressReports(total)

    assert [n for n in done if reports.due(n)] == reported
