"""Which reason a stage's error is counted under."""

import pytest

from rag.failures import StageFailure, reason_for


def test_a_stage_failure_carries_the_reason_it_was_raised_with() -> None:
    assert reason_for(StageFailure("rate_limit")) == "rate_limit"
    assert str(StageFailure("rate_limit")) == "rate_limit"


@pytest.mark.parametrize(
    ("error", "reason"),
    [
        (TimeoutError("took too long"), "timeout"),
        (ConnectionResetError("the server hung up"), "unavailable"),
        (ValueError("not a number"), "unexpected_error"),
        (KeyError("summary"), "unexpected_error"),
    ],
)
def test_an_error_a_stage_did_not_name_is_given_a_reason(
    error: Exception, reason: str
) -> None:
    assert reason_for(error) == reason


def test_the_reason_of_an_error_raised_from_another_is_the_one_named() -> None:
    """Implementations translate their library's errors: `raise StageFailure(...) from e`."""
    try:
        try:
            raise TimeoutError("read timed out")
        except TimeoutError as error:
            raise StageFailure("server_error") from error
    except StageFailure as error:
        assert reason_for(error) == "server_error"
