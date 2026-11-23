"""Checks on the cleaned text, before anything is paid for (decision 26)."""

from pydantic import PositiveInt

from rag.index.checks.base import Check, CheckSettings, registry
from rag.index.clean import body_length
from rag.models import CheckResult, Source


class ExtractionFailedSettings(CheckSettings):
    min_letters: PositiveInt


@registry.register
class ExtractionFailed(Check[ExtractionFailedSettings]):
    """Too little text left to be an article: a paywall, a cookie wall, a menu, a 404."""

    name = "extraction_failed"
    hook = "after_clean"
    cost = "free"
    settings_type = ExtractionFailedSettings

    def run(self, source: Source) -> CheckResult:
        if body_length(source.cleaned_text) < self.settings.min_letters:
            return self.reject()
        return self.passed()
