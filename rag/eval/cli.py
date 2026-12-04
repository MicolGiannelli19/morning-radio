"""The `eval` command: run one eval by name and print its result.

    uv run python -m eval <name>

The command picks the implementations each eval runs with, asks the clock and git
once, and prints the report. Nothing is stored yet: the runner returns the result
as a value, so a results store can be added here later.
"""

import argparse
import subprocess
import sys
from collections.abc import Callable, Mapping, Sequence
from datetime import UTC, date, datetime
from pathlib import Path
from typing import Any

from eval.harness import Eval, run_eval
from eval.report import report
from eval.sets import SETS_DIR, load_cases

type EvalFactory = Callable[[], Eval[Any, Any]]

EVALS: Mapping[str, EvalFactory] = {}
"""Every eval the command can run, by name. Each one is built only when it is run,
so picking its implementations never costs anything for the others."""


def checked_out_commit() -> str:
    """The short hash of the commit the code runs from, or "unknown" outside a git checkout."""
    try:
        return subprocess.run(
            ["git", "rev-parse", "--short", "HEAD"],
            cwd=Path(__file__).parent,
            capture_output=True,
            text=True,
            check=True,
        ).stdout.strip()
    except OSError, subprocess.CalledProcessError:
        return "unknown"


def main(
    argv: Sequence[str] | None = None,
    *,
    evals: Mapping[str, EvalFactory] = EVALS,
    sets_dir: Path = SETS_DIR,
    today: date | None = None,
    commit: str | None = None,
) -> int:
    parser = argparse.ArgumentParser(prog="python -m eval", description=__doc__)
    parser.add_argument("name", choices=sorted(evals), help="The eval to run.")
    args = parser.parse_args(argv)

    eval = evals[args.name]()
    result = run_eval(
        eval,
        load_cases(eval, sets_dir / f"{eval.name}.json"),
        today=today or datetime.now(UTC).date(),
        commit=commit or checked_out_commit(),
    )
    sys.stdout.write(report(result) + "\n")
    return 0
