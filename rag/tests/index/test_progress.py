import pytest

from rag.index.progress import StepTallies


def test_each_step_says_what_went_in_and_what_came_out_in_the_order_given() -> None:
    steps = StepTallies("clean", "date")
    steps.count("date", passed=True)
    steps.count("clean", passed=True)
    steps.count("clean", passed=False)

    assert list(steps.lines()) == [
        "clean: 2 in, 1 out, 0.00s",
        "date: 1 in, 1 out, 0.00s",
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

    assert list(steps.lines()) == ["embed: 0 in, 0 out, 3.50s"]
