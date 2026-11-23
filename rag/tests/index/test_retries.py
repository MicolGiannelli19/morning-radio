"""How many attempts a failing source gets, and how long it waits between them."""

from datetime import date

from rag.index.retries import RetryPolicy
from rag.models import Failure

AS_OF = date(2025, 5, 6)


def test_the_first_failed_attempt_is_tried_again_in_the_next_run() -> None:
    first = RetryPolicy().after_failing(None, reason="timeout", as_of=AS_OF)

    assert first == Failure(attempts=1, reason="timeout", retry_after=date(2025, 5, 7))


def test_each_attempt_waits_longer_than_the_one_before() -> None:
    policy = RetryPolicy(max_attempts=4)
    first = policy.after_failing(None, reason="timeout", as_of=AS_OF)

    second = policy.after_failing(first, reason="timeout", as_of=date(2025, 5, 7))
    third = policy.after_failing(second, reason="timeout", as_of=date(2025, 5, 9))

    assert (second.attempts, second.retry_after) == (2, date(2025, 5, 9))
    assert (third.attempts, third.retry_after) == (3, date(2025, 5, 13))


def test_the_reason_is_the_one_the_last_attempt_failed_for() -> None:
    first = RetryPolicy().after_failing(None, reason="timeout", as_of=AS_OF)

    second = RetryPolicy().after_failing(first, reason="rate_limit", as_of=AS_OF)

    assert second.reason == "rate_limit"


def test_a_source_that_has_used_every_attempt_is_dead() -> None:
    policy = RetryPolicy()
    second = Failure(attempts=2, reason="timeout", retry_after=AS_OF)

    third = policy.after_failing(second, reason="timeout", as_of=AS_OF)

    assert third == Failure(attempts=3, reason="timeout", retry_after=None)
    assert third.is_dead


def test_a_policy_can_give_more_attempts_and_wait_longer() -> None:
    policy = RetryPolicy(max_attempts=2, first_delay_days=7)

    first = policy.after_failing(None, reason="timeout", as_of=AS_OF)
    second = policy.after_failing(first, reason="timeout", as_of=date(2025, 5, 13))

    assert first.retry_after == date(2025, 5, 13)
    assert second.is_dead
