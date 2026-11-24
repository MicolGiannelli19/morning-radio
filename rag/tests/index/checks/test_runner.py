from collections.abc import Callable
from dataclasses import replace
from datetime import date
from pathlib import Path
from typing import get_args

import pytest

from rag.index.checks import (
    AsOfCheck,
    Check,
    Checks,
    ChecksConfigError,
    CheckServices,
    CheckSettings,
    ConfiguredChecks,
    CostTier,
    Hook,
    PassEverything,
    Registry,
    load_checks,
    registry,
)
from rag.models import CheckResult, Source, Status, Verdict

AS_OF = date(2025, 5, 6)
SOURCE = Source(
    id="s1", url="https://example.com/a", title="T", description="", raw_text="Text."
)


def check(
    check_name: str,
    says: Verdict = "pass",
    *,
    at: Hook = "on_load",
    costs: CostTier = "free",
) -> Check[CheckSettings]:
    """A check that always says the same thing, with the reason `why_<name>`."""

    class Always(Check[CheckSettings]):
        name = check_name
        hook = at
        cost = costs

        def run(self, source: Source) -> CheckResult:
            del source
            reason = "" if says == "pass" else f"why_{check_name}"
            return CheckResult(check_name, says, reason)

    return Always(CheckSettings(enabled=True), CheckServices())


def checks(*made: AsOfCheck[CheckSettings]) -> ConfiguredChecks:
    return ConfiguredChecks(made, version="test")


def run_both(made: ConfiguredChecks) -> Source:
    """The source after the checks on load and then after clean."""
    loaded = made.run("on_load", SOURCE, as_of=AS_OF)
    return made.run("after_clean", loaded, as_of=AS_OF)


def ran(source: Source) -> list[str]:
    return [result.check for result in source.check_results]


# The contract: every `Checks` must pass these.


@pytest.fixture(
    params=[PassEverything, lambda: load_checks(CheckServices())],
    ids=["PassEverything", "ConfiguredChecks"],
)
def any_checks(request: pytest.FixtureRequest) -> Checks:
    factory: Callable[[], Checks] = request.param
    return factory()


@pytest.mark.parametrize("hook", get_args(Hook))
def test_checks_only_ever_change_the_results_and_the_status(
    any_checks: Checks, hook: Hook
) -> None:
    after = any_checks.run(hook, SOURCE, as_of=AS_OF)
    assert replace(after, check_results=(), status=None) == SOURCE


@pytest.mark.parametrize("hook", get_args(Hook))
def test_a_status_is_never_cleared(any_checks: Checks, hook: Hook) -> None:
    flagged = replace(SOURCE, status=Status("flagged", "odd"))
    assert any_checks.run(hook, flagged, as_of=AS_OF).status is not None


def test_checks_have_a_version(any_checks: Checks) -> None:
    assert any_checks.version


# Running them


def test_there_are_four_fixed_hooks() -> None:
    assert get_args(Hook) == ("on_load", "after_clean", "after_date", "after_enrich")


def test_only_the_checks_at_the_hook_run() -> None:
    made = checks(
        check("a", at="on_load"),
        check("b", at="after_clean"),
        check("c", at="after_date"),
        check("d", at="after_enrich"),
    )
    assert ran(made.run("after_clean", SOURCE, as_of=AS_OF)) == ["b"]


def test_results_build_up_from_hook_to_hook() -> None:
    made = checks(check("a", at="on_load"), check("b", at="after_clean"))
    assert ran(run_both(made)) == ["a", "b"]


def test_cheaper_checks_run_first() -> None:
    made = checks(
        check("a", costs="paid"), check("b", costs="cheap"), check("c"), check("d")
    )
    assert ran(made.run("on_load", SOURCE, as_of=AS_OF)) == ["c", "d", "b", "a"]


@pytest.mark.parametrize(
    ("says", "status"),
    [
        ("pass", None),
        ("skip", None),
        ("flag", Status("flagged", "why_a")),
        ("reject", Status("rejected", "why_a")),
        ("fail", Status("failed", "why_a")),
    ],
)
def test_a_verdict_decides_the_status(says: Verdict, status: Status | None) -> None:
    assert checks(check("a", says)).run("on_load", SOURCE, as_of=AS_OF).status == status


@pytest.mark.parametrize("says", ["reject", "fail"])
def test_nothing_dearer_runs_once_a_source_is_stopped(says: Verdict) -> None:
    made = checks(check("a", says), check("b", costs="paid"))
    assert ran(made.run("on_load", SOURCE, as_of=AS_OF)) == ["a"]


@pytest.mark.parametrize("says", ["flag", "skip"])
def test_a_flag_or_a_skip_stops_nothing(says: Verdict) -> None:
    made = checks(check("a", says), check("b"))
    assert ran(made.run("on_load", SOURCE, as_of=AS_OF)) == ["a", "b"]


def test_the_first_flag_is_the_status_and_both_are_recorded() -> None:
    after = checks(check("a", "flag"), check("b", "flag")).run(
        "on_load", SOURCE, as_of=AS_OF
    )
    assert after.status == Status("flagged", "why_a")
    assert [r.reason for r in after.check_results] == ["why_a", "why_b"]


@pytest.mark.parametrize(
    ("says", "status"),
    [("reject", Status("rejected", "why_b")), ("fail", Status("failed", "why_b"))],
)
def test_a_rejection_or_failure_replaces_a_flag(says: Verdict, status: Status) -> None:
    made = checks(check("a", "flag"), check("b", says, at="after_clean"))
    after = run_both(made)
    assert after.status == status


def test_a_check_that_compares_dates_is_given_the_as_of_date() -> None:
    class AsOfTheFifth(AsOfCheck[CheckSettings]):
        name = "a"
        hook = "after_date"
        cost = "free"

        def run_as_of(self, source: Source, as_of: date) -> CheckResult:
            del source
            return self.reject() if as_of == date(2025, 5, 5) else self.passed()

    made = checks(AsOfTheFifth(CheckSettings(enabled=True), CheckServices()))
    before = made.run("after_date", SOURCE, as_of=date(2025, 5, 5))
    after = made.run("after_date", SOURCE, as_of=date(2025, 5, 6))
    assert [r.verdict for r in before.check_results] == ["reject"]
    assert [r.verdict for r in after.check_results] == ["pass"]


# Choosing them from the config file


@pytest.fixture
def registered() -> Registry:
    made = Registry()
    made.register(type(check("first", "reject")))
    made.register(type(check("second")))
    return made


def config(tmp_path: Path, text: str) -> Path:
    path = tmp_path / "checks.toml"
    path.write_text(text)
    return path


BOTH_ON = "[first]\nenabled = true\n[second]\nenabled = true\n"


def load(path: Path, registered: Registry) -> ConfiguredChecks:
    return load_checks(CheckServices(), config_file=path, registered=registered)


def test_a_check_that_is_turned_off_does_not_run(
    tmp_path: Path, registered: Registry
) -> None:
    path = config(tmp_path, "[first]\nenabled = false\n[second]\nenabled = true\n")
    assert ran(load(path, registered).run("on_load", SOURCE, as_of=AS_OF)) == ["second"]


@pytest.mark.parametrize(
    ("text", "message"),
    [
        ("[first]\nenabled = true\n", "no entry for second"),
        (BOTH_ON + "[third]\nenabled = true\n", "no check named third"),
        ("[first]\n[second]\nenabled = true\n", r"\[first\]"),
        ("[first]\nenabled = true\nmx = 1\n[second]\nenabled = true\n", r"\[first\]"),
    ],
    ids=["missing entry", "unknown check", "missing setting", "unknown setting"],
)
def test_a_config_that_does_not_match_the_checks_is_an_error(
    tmp_path: Path, registered: Registry, text: str, message: str
) -> None:
    with pytest.raises(ChecksConfigError, match=message):
        load(config(tmp_path, text), registered)


def test_two_checks_cannot_share_a_name(registered: Registry) -> None:
    with pytest.raises(ValueError, match="first"):
        registered.register(type(check("first")))


def test_the_version_changes_with_the_settings_and_not_with_comments_or_order(
    tmp_path: Path, registered: Registry
) -> None:
    def version(text: str) -> str:
        return load(config(tmp_path, text), registered).version

    reordered = "# Why\n[second]\nenabled = true\n[first]\nenabled = true\n"
    assert version(reordered) == version(BOTH_ON)
    assert version(BOTH_ON.replace("true", "false", 1)) != version(BOTH_ON)


def test_the_real_config_turns_on_every_load_check() -> None:
    made = load_checks(CheckServices())
    after = made.run("on_load", SOURCE, as_of=AS_OF)
    assert ran(after) == [c.name for c in registry if c.hook == "on_load"]
    assert after.check_results == (
        CheckResult("invalid_input", "pass"),
        CheckResult("unsafe_url", "pass"),
        CheckResult("too_large", "pass"),
        CheckResult("url_reputation", "skip", "not_configured"),
    )
    assert after.status is None
