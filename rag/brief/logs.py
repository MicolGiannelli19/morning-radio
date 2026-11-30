"""How `brief` shows its progress: short lines on stderr, easy to read during a run.

Logs hold counts and times only, never a profile or a source's text. They aren't
saved: to keep them, redirect stderr.
"""

import logging


class ProgressFormatter(logging.Formatter):
    """The time and the message. The level is named only when something went wrong."""

    def __init__(self) -> None:
        super().__init__("%(asctime)s %(message)s", datefmt="%H:%M:%S")

    def format(self, record: logging.LogRecord) -> str:
        line = super().format(record)
        if record.levelno < logging.WARNING:
            return line
        clock, _, message = line.partition(" ")
        return f"{clock} {record.levelname} {message}"


def show_logs() -> None:
    """Show this project's progress on stderr, and only warnings from the libraries."""
    handler = logging.StreamHandler()
    handler.setFormatter(ProgressFormatter())
    logging.basicConfig(handlers=[handler])
    for package in ("brief", "rag"):
        logging.getLogger(package).setLevel(logging.INFO)
