from eval.judge import FakeJudge, Judge


def test_the_fake_judge_gives_the_grade_it_was_told_for_an_item() -> None:
    judge: Judge = FakeJudge(grades={"Jazz began in New Orleans.": 2})

    assert judge.grade("Is this about jazz?", "Jazz began in New Orleans.") == 2


def test_the_fake_judge_gives_its_default_grade_to_any_other_item() -> None:
    judge: Judge = FakeJudge(default=1)

    assert judge.grade("Is this about jazz?", "Tides follow the moon.") == 1


def test_the_judge_says_its_version_so_a_run_can_show_which_judge_graded_it() -> None:
    assert FakeJudge().version == "fake-judge"
