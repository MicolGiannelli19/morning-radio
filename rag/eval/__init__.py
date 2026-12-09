"""The shared eval harness: every eval runs a stage over a labelled set and scores it the same way.

An eval is an adapter, which runs one pipeline stage through its interface, and the
metrics that score what it gave. A run returns its result as a value, so it can be
printed now and stored later without the runner changing.
"""

from eval.harness import Adapter, Eval, EvalResult, Metric, run_eval
from eval.report import report
from eval.sets import load_cases

__all__ = [
    "Adapter",
    "Eval",
    "EvalResult",
    "Metric",
    "load_cases",
    "report",
    "run_eval",
]
