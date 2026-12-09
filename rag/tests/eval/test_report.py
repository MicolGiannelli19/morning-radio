from datetime import date

from eval import EvalResult, report
from tests.eval.toy import WordCase

RESULT = EvalResult(
    eval_name="toy",
    today=date(2026, 12, 3),
    commit="abc1234",
    settings={"shouter": "upper", "model": "fake-8"},
    scores={"exact match": 0.5, "cases": 2.0},
    outputs=[
        (WordCase(word="jazz", expected="JAZZ"), "JAZZ"),
        (WordCase(word="moon", expected="wrong on purpose"), "MOON"),
    ],
)


def test_the_report_says_which_eval_ran_when_and_on_which_commit() -> None:
    assert report(RESULT).splitlines()[0] == "Eval toy on 2026-12-03 at abc1234"


def test_the_report_lists_the_settings_and_the_scores() -> None:
    text = report(RESULT)

    assert "  shouter  upper\n  model    fake-8\n" in text
    assert "  exact match  0.50\n  cases        2.00\n" in text


def test_the_report_shows_each_case_with_its_output() -> None:
    text = report(RESULT)

    assert "WordCase(word='jazz', expected='JAZZ')\n  -> 'JAZZ'" in text
    assert "WordCase(word='moon', expected='wrong on purpose')\n  -> 'MOON'" in text
