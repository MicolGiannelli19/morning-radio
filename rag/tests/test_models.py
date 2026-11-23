from datetime import date
from typing import Any

import pytest

from rag.models import DEAD, INDEXED, SKIPPED, CheckResult, Failure, Source, Status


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


def test_a_failure_that_is_waiting_keeps_the_reason_it_will_be_counted_under() -> None:
    waiting = Failure(attempts=1, reason="timeout", retry_after=date(2025, 5, 7))

    assert not waiting.is_dead
    assert waiting.status == Status("failed", "timeout")
    assert not waiting.due(date(2025, 5, 6))
    assert waiting.due(date(2025, 5, 7))


def test_a_failure_with_no_attempt_left_is_dead() -> None:
    dead = Failure(attempts=3, reason="timeout", retry_after=None)

    assert dead.is_dead
    assert dead.status == DEAD
    assert not dead.due(date(2099, 1, 1))


@pytest.mark.parametrize(
    ("attempts", "reason"), [(0, "timeout"), (-1, "timeout"), (1, "")]
)
def test_a_failure_must_count_an_attempt_and_say_why(
    attempts: int, reason: str
) -> None:
    with pytest.raises(ValueError, match="failure"):
        Failure(attempts=attempts, reason=reason, retry_after=None)


def test_a_source_has_no_failure_until_an_attempt_fails() -> None:
    assert Source("s1", "https://example.com/a", "A title", "", "text").failure is None
