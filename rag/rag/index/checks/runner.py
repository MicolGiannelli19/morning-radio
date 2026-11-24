"""Running the checks: which are on, in what order, and the status they lead to."""

import hashlib
import json
import tomllib
from collections.abc import Iterable, Mapping
from dataclasses import replace
from datetime import date
from pathlib import Path
from typing import Any, Protocol

from pydantic import ValidationError

from rag.index.checks.base import (
    COST_ORDER,
    AsOfCheck,
    CheckServices,
    Hook,
    Registry,
    registry,
)
from rag.models import CheckResult, Source, Status

CONFIG_FILE = Path(__file__).with_name("checks.toml")


class ChecksConfigError(Exception):
    """`checks.toml` and the registered checks don't agree."""


class Checks(Protocol):
    version: str
    """Changes whenever the checks or their settings do, so runs can be compared."""

    def run(self, hook: Hook, source: Source, *, as_of: date) -> Source:
        """The source with this hook's check results and, if they decided it, its status.

        A rejected or failed source goes no further. A flagged one carries on
        with its first flag, which a later rejection or failure replaces. A
        status is never cleared, and nothing else about the source changes.
        """
        ...


class PassEverything:
    """Offline fake: no checks, so no source is ever stopped."""

    version = "pass-everything-0"

    def run(self, hook: Hook, source: Source, *, as_of: date) -> Source:
        del hook, as_of
        return source


class ConfiguredChecks:
    """The checks that are on, run cheapest first and stopped at the first that decides."""

    def __init__(self, checks: Iterable[AsOfCheck[Any]], *, version: str) -> None:
        self.version = version
        # Sorting is stable, so checks of one cost keep the order they were given.
        self._checks = sorted(checks, key=lambda check: COST_ORDER.index(check.cost))

    def run(self, hook: Hook, source: Source, *, as_of: date) -> Source:
        for check in self._checks:
            if check.hook != hook:
                continue
            result = check.run_as_of(source, as_of)
            source = replace(
                source,
                check_results=(*source.check_results, result),
                status=_status_after(source.status, result),
            )
            if result.verdict in ("reject", "fail"):
                break
        return source


def _status_after(status: Status | None, result: CheckResult) -> Status | None:
    match result.verdict:
        case "reject":
            return Status("rejected", result.reason)
        case "fail":
            return Status("failed", result.reason)
        case "flag":
            return status or Status("flagged", result.reason)
        case "pass" | "skip":
            return status


def load_checks(
    services: CheckServices,
    *,
    config_file: Path = CONFIG_FILE,
    registered: Registry = registry,
) -> ConfiguredChecks:
    """The checks `config_file` turns on.

    Every registered check needs an entry, on or off, and every entry needs a
    check, so a typo or a forgotten entry is an error and never a check that
    silently doesn't run.
    """
    config = tomllib.loads(config_file.read_text(encoding="utf-8"))
    available = {check.name: check for check in registered}
    if missing := available.keys() - config.keys():
        raise ChecksConfigError(f"no entry for {', '.join(sorted(missing))}")
    if unknown := config.keys() - available.keys():
        raise ChecksConfigError(f"no check named {', '.join(sorted(unknown))}")

    checks: list[AsOfCheck[Any]] = []
    for name, check in available.items():
        try:
            settings = check.settings_type.model_validate(config[name])
        except ValidationError as error:
            raise ChecksConfigError(f"[{name}] {error}") from error
        if settings.enabled:
            checks.append(check(settings, services))
    return ConfiguredChecks(checks, version=_version(config))


def _version(config: Mapping[str, Any]) -> str:
    """A hash of the settings, so comments and the order of the entries change nothing."""
    canonical = json.dumps(config, sort_keys=True, default=str)
    return hashlib.sha256(canonical.encode()).hexdigest()[:12]
