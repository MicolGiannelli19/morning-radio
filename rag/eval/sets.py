"""Labelled sets: one JSON file per eval in `eval/sets/`, a list of cases the eval knows how to read."""

import json
from pathlib import Path

from eval.harness import Eval

SETS_DIR = Path(__file__).parent / "sets"


def load_cases[Case, Output](eval: Eval[Case, Output], path: Path) -> list[Case]:
    cases = [eval.parse_case(raw) for raw in json.loads(path.read_text())]
    if not cases:
        # Every metric scores the set as a whole, and an empty set has no score.
        raise ValueError(f"The labelled set {path} has no cases.")
    return cases
