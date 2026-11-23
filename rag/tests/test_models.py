from typing import Any

import pytest

from rag.models import INDEXED, SKIPPED, CheckResult, Status


def test_a_status_is_written_with_its_reason() -> None:
    assert str(INDEXED) == "indexed"
    assert str(SKIPPED) == "skipped"
    assert str(Status("rejected", "unsafe_url")) == "rejected:unsafe_url"
    assert str(Status("dead")) == "dead"


@pytest.mark.parametrize("kind", ["rejected", "flagged", "failed"])
def test_rejected_flagged_and_failed_must_say_why(kind: Any) -> None:
    with pytest.raises(ValueError, match=kind):
        Status(kind)


@pytest.mark.parametrize("kind", ["indexed", "skipped", "dead"])
def test_the_other_statuses_have_no_reason(kind: Any) -> None:
    with pytest.raises(ValueError, match=kind):
        Status(kind, "because")


def test_only_a_flagged_source_carries_on() -> None:
    assert not Status("flagged", "odd").ends_processing
    assert Status("rejected", "bad").ends_processing
    assert Status("failed", "down").ends_processing


@pytest.mark.parametrize("verdict", ["reject", "flag", "fail", "skip"])
def test_every_verdict_but_a_pass_must_say_why(verdict: Any) -> None:
    with pytest.raises(ValueError, match=verdict):
        CheckResult("a_check", verdict)


def test_a_pass_has_no_reason() -> None:
    with pytest.raises(ValueError, match="pass"):
        CheckResult("a_check", "pass", "because")
