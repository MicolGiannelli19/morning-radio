import logging
import re

from brief.logs import ProgressFormatter


def line(level: int, message: str) -> str:
    record = logging.LogRecord("rag", level, __file__, 1, message, None, None)
    return ProgressFormatter().format(record)


def test_progress_is_the_time_then_the_message() -> None:
    assert re.fullmatch(
        r"\d\d:\d\d:\d\d Index run abc started",
        line(logging.INFO, "Index run abc started"),
    )


def test_a_problem_names_its_level() -> None:
    assert re.fullmatch(
        r"\d\d:\d\d:\d\d WARNING Slow source", line(logging.WARNING, "Slow source")
    )
    assert re.fullmatch(
        r"\d\d:\d\d:\d\d ERROR Index run abc stopped",
        line(logging.ERROR, "Index run abc stopped"),
    )
