"""The judge: an LLM that grades one item against a rubric, for the metrics that need one.

Every LLM-judge metric uses this one interface, so the judge can be swapped like any
other component. Its version is shown with each result, since a different judge gives
different grades.
"""

from collections.abc import Mapping
from typing import Protocol


class Judge(Protocol):
    version: str

    def grade(self, rubric: str, item: str) -> int:
        """The item's grade on the rubric's scale."""
        ...


class FakeJudge:
    """Offline stand-in: the grade it was given for an item, or its default."""

    version = "fake-judge"

    def __init__(
        self, grades: Mapping[str, int] | None = None, default: int = 0
    ) -> None:
        self.grades = dict(grades or {})
        self.default = default

    def grade(self, rubric: str, item: str) -> int:  # noqa: ARG002
        return self.grades.get(item, self.default)
