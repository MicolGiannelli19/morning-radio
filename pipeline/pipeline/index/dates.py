"""Date by rules (I3): give a source its published date, never a guessed one.

The real dater tries the loader's `published_at`, then the URL, then the top of
the text. The LLM is the last resort and lives in the enricher.
"""

import re
from dataclasses import dataclass
from datetime import date
from typing import Protocol

from pipeline.index.models import RawSource
from pipeline.models import DateMethod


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


# 2025/04/10, 2025-04-24 or 20250506, with no digit directly either side.
URL_DATE = re.compile(r"(?<!\d)(20\d\d)([/-]?)(\d\d)\2(\d\d)(?!\d)")


class UrlDater:
    """Walking-skeleton stand-in: only looks for a full date in the URL."""

    def find_date(
        self, source: RawSource, *, cleaned_text: str, as_of: date
    ) -> DateFinding | None:
        for match in URL_DATE.finditer(source.url):
            year, _, month, day = match.groups()
            try:
                found = date(int(year), int(month), int(day))
            except ValueError:
                continue
            if found <= as_of:
                return DateFinding(published_at=found, method="url")
        return None
