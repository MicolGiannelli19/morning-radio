import json
from pathlib import Path

import pytest

from eval import load_cases
from tests.eval.toy import WordCase, toy_eval


def test_a_labelled_set_is_read_into_typed_cases(tmp_path: Path) -> None:
    path = tmp_path / "toy.json"
    path.write_text(
        json.dumps(
            [{"word": "jazz", "expected": "JAZZ"}, {"word": "tide", "expected": "TIDE"}]
        )
    )

    assert load_cases(toy_eval(), path) == [
        WordCase(word="jazz", expected="JAZZ"),
        WordCase(word="tide", expected="TIDE"),
    ]


def test_an_empty_labelled_set_is_refused(tmp_path: Path) -> None:
    path = tmp_path / "toy.json"
    path.write_text("[]")

    with pytest.raises(ValueError, match="no cases"):
        load_cases(toy_eval(), path)
