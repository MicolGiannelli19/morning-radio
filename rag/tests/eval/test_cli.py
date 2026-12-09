import json
import re
from datetime import date
from pathlib import Path

import pytest

from eval.cli import main
from tests.eval.toy import toy_eval


@pytest.fixture
def sets_dir(tmp_path: Path) -> Path:
    (tmp_path / "toy.json").write_text(
        json.dumps(
            [{"word": "jazz", "expected": "JAZZ"}, {"word": "moon", "expected": "no"}]
        )
    )
    return tmp_path


def test_an_eval_is_run_by_name_and_its_report_printed(
    sets_dir: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    code = main(
        ["toy"],
        evals={"toy": toy_eval},
        sets_dir=sets_dir,
        today=date(2026, 12, 3),
        commit="abc1234",
    )

    out = capsys.readouterr().out
    assert code == 0
    assert out.startswith("Eval toy on 2026-12-03 at abc1234\n")
    assert "  exact match  0.50\n" in out
    assert "  -> 'MOON'" in out


def test_without_a_date_or_commit_the_run_uses_today_and_the_checked_out_commit(
    sets_dir: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    main(["toy"], evals={"toy": toy_eval}, sets_dir=sets_dir)

    first_line = capsys.readouterr().out.splitlines()[0]
    assert re.fullmatch(r"Eval toy on \d{4}-\d{2}-\d{2} at [0-9a-f]{7,}", first_line)


def test_an_unknown_eval_is_refused_with_the_names_it_knows(
    sets_dir: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    with pytest.raises(SystemExit) as exit:
        main(["retrieval"], evals={"toy": toy_eval}, sets_dir=sets_dir)

    assert exit.value.code == 2
    # Python versions differ on whether argparse quotes the choices, so match either.
    assert re.search(
        r"invalid choice: 'retrieval' \(choose from '?toy'?\)", capsys.readouterr().err
    )
