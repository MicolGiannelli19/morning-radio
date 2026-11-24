"""Checks on what the LLM said about a source (decision 26)."""

from rag.index.checks.after_date import StaleOnArrival
from rag.index.checks.base import Check, CheckSettings, registry
from rag.models import CheckResult, Source


@registry.register
class NotArticle(Check[CheckSettings]):
    """A listing or index page. Reports, bills, preprints and other documents are articles."""

    name = "not_article"
    hook = "after_enrich"
    cost = "free"

    def run(self, source: Source) -> CheckResult:
        return self.passed() if source.is_article else self.reject()


@registry.register
class StaleLlmDate(StaleOnArrival):
    """The same rule as `stale_on_arrival`, for a source that only the LLM could date.

    A source nothing has dated passes.
    """

    name = "stale_llm_date"
    hook = "after_enrich"


@registry.register
class SuspectedInjection(Check[CheckSettings]):
    """The page holds instructions aimed at an LLM, so a person has to review it."""

    name = "suspected_injection"
    hook = "after_enrich"
    cost = "free"

    def run(self, source: Source) -> CheckResult:
        return self.flag() if source.suspected_injection else self.passed()
