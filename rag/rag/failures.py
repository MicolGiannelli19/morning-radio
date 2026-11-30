"""When a stage fails (I9): the reason the failure is counted under.

A stage that can't finish raises. The pipeline turns that into
`failed:<reason>` for one source and carries on with the rest of the run
(decision 25). The reasons are a fixed, small set, because every run counts
sources by reason and the dashboard groups on it.

An implementation translates its library's errors into one of them, so no
provider's exception types reach the pipeline:

    try:
        ...
    except RateLimitError as error:
        raise StageFailure("rate_limit") from error

An error that no source can get past, such as a refused API key, is `RunFatal`
instead: it stops the whole run, rather than failing every source in turn and
using up their attempts.
"""

from typing import Literal

FailureReason = Literal[
    "timeout",
    "rate_limit",
    "server_error",
    "malformed_output",
    "unavailable",
    "unexpected_error",
]
"""Why a stage failed. `unexpected_error` is for anything no stage named."""

UNEXPECTED: FailureReason = "unexpected_error"
"""The reason for an error no stage named, which is a bug rather than an outage."""


class StageFailure(Exception):
    """A stage could not finish this source, for a reason that may not last."""

    def __init__(self, reason: FailureReason) -> None:
        super().__init__(reason)
        self.reason = reason

    def __str__(self) -> str:
        return self.reason


class RunFatal(Exception):
    """An error that would fail every source the same way, so the run stops.

    Its message names the cause, and never quotes a key or a source.
    """


def reason_for(error: Exception) -> FailureReason:
    """The reason to count this error under: the one it names, or what it looks like."""
    match error:
        case StageFailure():
            return error.reason
        case TimeoutError():
            return "timeout"
        case ConnectionError():
            return "unavailable"
        case _:
            return UNEXPECTED
