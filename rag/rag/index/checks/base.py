"""What a check is, and the registry they are listed in (ADR 0003, decision 24)."""

from abc import ABC, abstractmethod
from collections.abc import Iterator
from dataclasses import dataclass
from datetime import date
from typing import Any, ClassVar, Literal, get_args

from pydantic import BaseModel, ConfigDict

from rag.index.checks.url_reputation import UrlReputationService
from rag.models import CheckResult, Source

Hook = Literal["on_load", "after_clean", "after_date", "after_enrich"]

CostTier = Literal["free", "cheap", "paid"]
"""Free runs on this machine, cheap makes a network call, and paid is billed per call."""

COST_ORDER: tuple[CostTier, ...] = get_args(CostTier)


class CheckSettings(BaseModel):
    """One check's entry in `checks.toml`. A check with thresholds adds them as fields."""

    model_config = ConfigDict(extra="forbid", frozen=True)

    enabled: bool


@dataclass(frozen=True, slots=True)
class CheckServices:
    """The outside services checks may call. None means it isn't set up."""

    url_reputation: UrlReputationService | None = None


class AsOfCheck[S: CheckSettings](ABC):
    """One condition a source must meet, run at one hook and told the as-of date.

    Its name is also its entry in `checks.toml`. A check that compares dates is
    one of these. Most don't, and are a `Check`.
    """

    name: ClassVar[str]
    hook: ClassVar[Hook]
    cost: ClassVar[CostTier]
    settings_type: ClassVar[type[CheckSettings]] = CheckSettings

    def __init__(self, settings: S, services: CheckServices) -> None:
        self.settings = settings
        self.services = services

    @abstractmethod
    def run_as_of(self, source: Source, as_of: date) -> CheckResult:
        """Judge the source in a run that treats `as_of` as today.

        Only the fields filled in before this hook can be read.
        """

    def passed(self) -> CheckResult:
        return CheckResult(self.name, "pass")

    def reject(self, reason: str = "") -> CheckResult:
        """A permanent problem. The reason is the check's name unless it gives one.

        Checks that find the same problem give the same reason, so it is counted
        once: `url_reputation` rejects as `unsafe_url`.
        """
        return CheckResult(self.name, "reject", reason or self.name)

    def flag(self, reason: str = "") -> CheckResult:
        """Index the source, but hold it back from briefings."""
        return CheckResult(self.name, "flag", reason or self.name)

    def fail(self, reason: str) -> CheckResult:
        """A temporary error, such as a timeout. A later run tries the source again."""
        return CheckResult(self.name, "fail", reason)

    def skip(self, reason: str) -> CheckResult:
        """The check couldn't run. The source is not held back for it."""
        return CheckResult(self.name, "skip", reason)


class Check[S: CheckSettings](AsOfCheck[S]):
    """A check that says the same whatever the date, as most do."""

    @abstractmethod
    def run(self, source: Source) -> CheckResult:
        """Judge the source. Only the fields filled in before this hook can be read."""

    def run_as_of(self, source: Source, as_of: date) -> CheckResult:
        del as_of
        return self.run(source)


class Registry:
    """Every check there is, by name."""

    def __init__(self) -> None:
        self._checks: dict[str, type[AsOfCheck[Any]]] = {}

    def register[C: type[AsOfCheck[Any]]](self, check: C) -> C:
        """Class decorator. Two checks can't share a name."""
        if check.name in self._checks:
            raise ValueError(f"two checks are named {check.name!r}")
        self._checks[check.name] = check
        return check

    def __iter__(self) -> Iterator[type[AsOfCheck[Any]]]:
        return iter(self._checks.values())


registry = Registry()
"""The checks the pipeline runs. Tests make their own."""
