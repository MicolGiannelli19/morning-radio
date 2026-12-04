from datetime import date

from eval import run_eval
from tests.eval.toy import ShoutAdapter, WordCase, toy_eval

CASES = [
    WordCase(word="jazz", expected="JAZZ"),
    WordCase(word="tide", expected="TIDE"),
    WordCase(word="moon", expected="wrong on purpose"),
    WordCase(word="fern", expected="FERN"),
]


def test_a_run_scores_the_whole_set_with_every_metric() -> None:
    result = run_eval(toy_eval(), CASES, today=date(2026, 12, 3), commit="abc1234")

    assert result.scores == {"exact match": 0.75, "cases": 4.0}


def test_the_adapter_runs_once_over_the_whole_set() -> None:
    adapter = ShoutAdapter()

    run_eval(toy_eval(adapter), CASES, today=date(2026, 12, 3), commit="abc1234")

    assert adapter.runs == 1


def test_a_run_keeps_each_case_next_to_its_output_and_says_what_was_run() -> None:
    result = run_eval(toy_eval(), CASES[:2], today=date(2026, 12, 3), commit="abc1234")

    assert result.outputs == [
        (WordCase(word="jazz", expected="JAZZ"), "JAZZ"),
        (WordCase(word="tide", expected="TIDE"), "TIDE"),
    ]
    assert (result.eval_name, result.today, result.commit, result.settings) == (
        "toy",
        date(2026, 12, 3),
        "abc1234",
        {"shouter": "upper"},
    )
