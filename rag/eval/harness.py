"""Run one eval over its labelled set and score it."""

from collections.abc import Callable, Mapping, Sequence
from dataclasses import dataclass
from datetime import date
from typing import Any, Protocol


class Adapter[Case, Output](Protocol):
    def run(self, cases: Sequence[Case]) -> Sequence[Output]:
        """The stage's output for each case, in order.

        It gets the whole labelled set, so work shared by every case, such as
        building an index, happens once per run.
        """
        ...


class Metric[Case, Output](Protocol):
    name: str

    def score(self, cases: Sequence[Case], outputs: Sequence[Output]) -> float:
        """One number for the whole set, so it can score each case or the set as a whole."""
        ...


@dataclass(frozen=True)
class Eval[Case, Output]:
    name: str
    parse_case: Callable[[dict[str, Any]], Case]
    adapter: Adapter[Case, Output]
    metrics: Sequence[Metric[Case, Output]]
    settings: Mapping[str, str]
    """The component settings under test, shown with the result."""


@dataclass(frozen=True)
class EvalResult[Case, Output]:
    eval_name: str
    today: date
    commit: str
    settings: Mapping[str, str]
    scores: dict[str, float]
    outputs: list[tuple[Case, Output]]


def run_eval[Case, Output](
    eval: Eval[Case, Output], cases: Sequence[Case], *, today: date, commit: str
) -> EvalResult[Case, Output]:
    outputs = list(eval.adapter.run(cases))
    return EvalResult(
        eval_name=eval.name,
        today=today,
        commit=commit,
        settings=dict(eval.settings),
        scores={metric.name: metric.score(cases, outputs) for metric in eval.metrics},
        outputs=list(zip(cases, outputs, strict=True)),
    )
