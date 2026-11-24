"""Date by rules (I3, decision 15): give a source its published date, never a guessed one.

The LLM reads what the rules leave undated, so a rule that isn't sure finds
nothing. A month with no day is not a published date: the day would be made up.
"""

import re
from dataclasses import dataclass
from datetime import date, datetime
from typing import Protocol

from rag.index.clean import visible_text
from rag.index.models import RawSource
from rag.models import DateMethod


@dataclass(frozen=True, slots=True)
class DateFinding:
    published_at: date
    method: DateMethod


class Dater(Protocol):
    def find_date(
        self, source: RawSource, *, cleaned_text: str, as_of: date
    ) -> DateFinding | None:
        """The published date and how it was found, or None if no rule found one.

        A date after `as_of` is never returned.
        """
        ...


class RuleDater:
    """The loader's date, then the URL's, then the text's: the first that isn't in the future."""

    def find_date(
        self, source: RawSource, *, cleaned_text: str, as_of: date
    ) -> DateFinding | None:
        rules: tuple[tuple[DateMethod, date | None], ...] = (
            ("loader", source.published_at),
            ("url", _date_in_url(source.url)),
            ("text", _date_in_text(cleaned_text)),
        )
        for method, found in rules:
            if found is not None and found <= as_of:
                return DateFinding(found, method)
        return None


# 2025/04/10, 2025-04-24 or 20250506, with no digit directly either side. Not
# 2025/04/10-ways-to-save: there the 10 belongs to the title.
URL_DATE = re.compile(r"(?<!\d)(20\d\d)([/-]?)(\d\d)\2(\d\d)(?!\d|(?<=/\d\d)-)")


def _date_in_url(url: str) -> date | None:
    for match in URL_DATE.finditer(url):
        year, _, month, day = match.groups()
        try:
            return date(int(year), int(month), int(day))
        except ValueError:
            continue
    return None


TOP_CHARS = 1500
"""How much of the cleaned text is near the top."""

# A whole line: April 30, 2025 or 30 April 2025, with or without its label and weekday.
DATE_LINE = re.compile(
    r"(?:(published)|date)?[:\s]*(?:[a-z]{3,6}day,? )?"
    r"(?:([a-z]{3,9}) (\d{1,2}), (20\d\d)|(\d{1,2}) ([a-z]{3,9}) (20\d\d))",
    re.IGNORECASE,
)


def _date_in_text(text: str) -> date | None:
    """The first date labelled as published, or the one date that every date line gives.

    Lines that differ are not chosen between: one may be today's date, an event's
    or another page's.
    """
    dates = set()
    for line in text[:TOP_CHARS].split("\n"):
        match = DATE_LINE.fullmatch(visible_text(line))
        if match is None:
            continue
        published, m1, d1, y1, d2, m2, y2 = match.groups()
        month, day, year = (m1, d1, y1) if m1 else (m2, d2, y2)
        try:
            found = datetime.strptime(f"{month[:3]} {day} {year}", "%b %d %Y").date()
        except ValueError:
            continue
        if published:
            return found
        dates.add(found)
    return dates.pop() if len(dates) == 1 else None
