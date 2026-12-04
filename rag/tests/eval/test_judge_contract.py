"""Contract tests: every `Judge` must pass these. Add a new judge to `JUDGES`."""

import pytest

from eval.judge import FakeJudge, Judge

JUDGES = [pytest.param(FakeJudge(), id="fake")]


@pytest.mark.parametrize("judge", JUDGES)
def test_a_judge_gives_a_whole_number_grade(judge: Judge) -> None:
    grade = judge.grade(
        "Grade 0, 1 or 2: is this about jazz?", "Jazz began in New Orleans."
    )

    assert isinstance(grade, int)


@pytest.mark.parametrize("judge", JUDGES)
def test_a_judge_names_its_version(judge: Judge) -> None:
    assert isinstance(judge.version, str) and judge.version
