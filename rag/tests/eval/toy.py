"""A toy eval for testing the harness: it shouts each word, and is scored on how many it got right."""

from collections.abc import Sequence
from dataclasses import dataclass
from typing import Any

from eval import Eval


@dataclass(frozen=True)
class WordCase:
    word: str
    expected: str


def parse_case(raw: dict[str, Any]) -> WordCase:
    return WordCase(word=raw["word"], expected=raw["expected"])


class ShoutAdapter:
    """Records how often it was run, to show the harness runs it once per eval run."""

    def __init__(self) -> None:
        self.runs = 0

    def run(self, cases: Sequence[WordCase]) -> list[str]:
        self.runs += 1
        return [case.word.upper() for case in cases]


class ExactMatch:
    name = "exact match"

    def score(self, cases: Sequence[WordCase], outputs: Sequence[str]) -> float:
        right = sum(
            case.expected == output for case, output in zip(cases, outputs, strict=True)
        )
        return right / len(cases)


class CaseCount:
    name = "cases"

    def score(self, cases: Sequence[WordCase], outputs: Sequence[str]) -> float:  # noqa: ARG002
        return float(len(cases))


def toy_eval(adapter: ShoutAdapter | None = None) -> Eval[WordCase, str]:
    return Eval(
        name="toy",
        parse_case=parse_case,
        adapter=adapter or ShoutAdapter(),
        metrics=(ExactMatch(), CaseCount()),
        settings={"shouter": "upper"},
    )
