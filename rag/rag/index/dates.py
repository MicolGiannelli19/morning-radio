"""Date by rules (I3, decision 15): give a source its published date, never a guessed one.

The rules are tried in order, and the first that finds a date wins: the loader's
`published_at`, then the URL, then the top of the text. A wrong date is worse
than none, because the LLM reads every source the rules leave undated. So a rule
that could be reading something else (an update, an event, a list of other
pages) finds nothing.

A month with no day is not a published date, because the day would be made up.
"""

import re
from collections.abc import Iterator, Sequence
from dataclasses import dataclass
from datetime import date
from typing import Protocol
from urllib.parse import urlsplit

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


class LoaderDater:
    """The date the scraper read from the page's own metadata."""

    def find_date(
        self, source: RawSource, *, cleaned_text: str, as_of: date
    ) -> DateFinding | None:
        del cleaned_text
        if source.published_at is None or source.published_at > as_of:
            return None
        return DateFinding(source.published_at, "loader")


# 2025-04-24, 20250506 or 2025/04/10. With slashes the day must be a whole part of
# the path: in 2025/04/10-ways-to-save, the 10 belongs to the title.
_URL_DATE = re.compile(
    r"(?<!\d)(20\d\d)(?:(-?)(\d\d)\2(\d\d)(?!\d)|/(\d\d)/(\d\d)(?=/|$))"
)


class UrlDater:
    """A full date in the path of the URL."""

    def find_date(
        self, source: RawSource, *, cleaned_text: str, as_of: date
    ) -> DateFinding | None:
        del cleaned_text
        try:
            path = urlsplit(source.url).path
        except ValueError:
            return None
        for match in _URL_DATE.finditer(path):
            year, _, *parts = match.groups()
            month, day = (part for part in parts if part)
            found = _real_date(int(year), int(month), int(day))
            if found is not None and found <= as_of:
                return DateFinding(found, "url")
        return None


class TextDater:
    """A line near the top of the text that gives nothing but a date.

    Such a line may also hold what usually stands next to a published date (a
    label, a time, an author), and the place and date that open a press release
    count too. A date in a sentence or a title doesn't.

    A date labelled as published wins. Without a label, every such line has to
    give the same date: where they differ, one of them is today's date, an event
    or another page, and which can't be told.
    """

    def find_date(
        self, source: RawSource, *, cleaned_text: str, as_of: date
    ) -> DateFinding | None:
        del source
        datelines = list(_datelines(cleaned_text))
        labelled = [d for d in datelines if d.is_published and d.day]
        agreeing = labelled[:1] or datelines
        if len({(d.year, d.month) for d in agreeing}) != 1:
            return None
        days = {d.day for d in agreeing if d.day}
        if len(days) != 1:
            return None
        found = date(agreeing[0].year, agreeing[0].month, days.pop())
        return DateFinding(found, "text") if found <= as_of else None


class RuleDater:
    """The first rule that finds a date, in order."""

    def __init__(
        self, rules: Sequence[Dater] = (LoaderDater(), UrlDater(), TextDater())
    ) -> None:
        self.rules = tuple(rules)

    def find_date(
        self, source: RawSource, *, cleaned_text: str, as_of: date
    ) -> DateFinding | None:
        for rule in self.rules:
            found = rule.find_date(source, cleaned_text=cleaned_text, as_of=as_of)
            if found is not None:
                return found
        return None


TOP_CHARS = 1500
"""How much of the text a reader sees is near the top. The line it ends on counts too."""

LINE_CHARS = 4000
"""How much of one line is read, so that a hostile page costs no more than a normal one."""

DATELINE_CHARS = 200
"""A longer line gives more than a date, unless it opens a press release."""

_MONTHS = (
    "jan(?:uary)?|feb(?:ruary)?|mar(?:ch)?|apr(?:il)?|may|june?|july?"
    "|aug(?:ust)?|sept?(?:ember)?|oct(?:ober)?|nov(?:ember)?|dec(?:ember)?"
)
_MONTH_NUMBERS = {
    name: number
    for number, name in enumerate(
        "jan feb mar apr may jun jul aug sep oct nov dec".split(), start=1
    )
}
_NO_LETTER_BEFORE = r"(?<![^\W\d_])"

# English month names only. A source in another language goes to the LLM.
_DATE = (
    rf"(?i:(?<!\d)(?P<d1>\d{{1,2}})(?:st|nd|rd|th)?\.?\s{{1,3}}(?P<m1>{_MONTHS})\b\.?,?\s{{1,3}}(?P<y1>20\d\d)(?!\d)"
    rf"|{_NO_LETTER_BEFORE}(?P<m2>{_MONTHS})\b\.?\s{{1,3}}(?P<d2>\d{{1,2}})(?:st|nd|rd|th)?,?\s{{1,3}}(?P<y2>20\d\d)(?!\d)"
    rf"|{_NO_LETTER_BEFORE}(?P<m3>{_MONTHS})\b\.?,?\s{{1,3}}(?P<y3>20\d\d)(?!\d)"
    r"|(?<![\d./-])(?P<y4>20\d\d)(?P<s4>[-/.])(?P<m4>\d{1,2})(?P=s4)(?P<d4>\d{1,2})(?!\.?\d)"
    r"|(?<![\d./-])(?P<a5>\d{1,2})(?P<s5>[-/.])(?P<b5>\d{1,2})(?P=s5)(?P<y5>20\d\d)(?!\d))"
)
_FIND_DATE = re.compile(_DATE)
_MARK = "\x00"
"""Stands for a date that was read, while the rest of its line is looked at."""

_WEEKDAY = re.compile(
    rf"(?i:{_NO_LETTER_BEFORE}(?:mon|tues?|wed(?:nes)?|thu(?:rs)?|fri|sat(?:ur)?|sun)(?:day)?\b)"
)
_TIME = (
    r"(?i:(?<![\d:])T?\d{1,2}(?:[:.h]\d\d(?::\d\d(?:\.\d{1,6})?)?(?!\d)\s?(?:[ap]\.?m\b\.?)?"
    r"|\s?[ap]\.?m\b\.?))"
)
_FIND_TIME = re.compile(_TIME)
_TIME_ZONE = re.compile(
    rf"{_NO_LETTER_BEFORE}(?:UTC|GMT|[AECMP][SD]T|AK[SD]T|HA?[SD]T|[ECMP]T|BST|[CEW]ES?T"
    r"|IST|SGT|HKT|JST|KST|A[CEW][SD]T|NZ[SD]T|Z)(?:\s?[+-]\d{1,2}(?::?\d\d)?)?(?![^\W\d_])"
)
_READING_TIME = re.compile(
    r"(?i:(?<!\d)\d{1,3}[\s-]{0,3}min(?:ute)?s?\b\.?(?:\sread\b)?)"
)
_BYLINE = re.compile(
    rf"(?i:{_NO_LETTER_BEFORE}(?:written\sby|by|from)\b)[:\s]{{0,3}}(?=[|]|[^\W\d_a-z])"
    r"(?:(?:[^\W\d_a-z][\w.'’-]*+|and\b|[|,&])\s*+)++"
)
_PUBLISHED = (
    rf"(?i:{_NO_LETTER_BEFORE}(?:(?:first|originally|publicly)\s)?(?:published|posted"
    r"|released|issued|publication\sdate|publish\sdate|date\sof\spublication"
    r"|date\sp(?:ublish|ost)ed)(?:\s(?:on|in)\b)?)"
)
_FIND_PUBLISHED = re.compile(_PUBLISHED)
_PUBLISHED_ON = re.compile(rf"{_PUBLISHED}[\s:|,.–—-]{{0,6}}{_MARK}")
_ENDS_PUBLISHED = re.compile(rf"{_PUBLISHED}[\s:]{{0,3}}$")

_UPDATED = r"(?i:(?:(?:last|latest)\s)?(?:updated|modified|edited|revised|reviewed|amended|corrected))"
_UPDATED_ON = re.compile(
    rf"{_UPDATED}(?i:\s(?:on|at)\b)?[\s:,–—-]{{0,5}}{_DATE}(?:[\s,–—-]{{0,4}}{_TIME})?"
)
_ENDS_UPDATED = re.compile(rf"{_UPDATED}\W{{0,3}}$")
_ENDS_ABOUT_SOMETHING_ELSE = re.compile(
    rf"(?:{_UPDATED}|:|(?i:\b(?:at|by|on|until|till|to|from|before|after|is|deadline"
    r"|closes|closed|ends|starts|opens|opened|expires)))\W{0,3}$"
)
"""A line that leads into a date on the next one, and not a published date."""

# CITY, State, May 2, 2025 /PRNewswire/ -- and the first sentence. The place is
# capitalised words only, so a sentence that happens to hold a date isn't one.
_PRESS_RELEASE = re.compile(
    r"(?:(?:[^\W\d_a-z][^\W\d_]*+(?:[.'’][^\W\d_]*+)*+|and|of|de)[\s,|–—/(-]++){1,10}"
    rf"(?:(?<=[,|–—(-])|(?<=[,|–—(-]\s)){_DATE}"
    r"\)?\s{0,2}(?:--|[–—]|-\s|/|\()(?!\s*\d)(?=.{40})"
)

_LINE = re.compile(r"[^\n]+")
_LINK = re.compile(
    r"\[([^\[\]]*)\]\([^()\s]*(?:\([^()\s]*\)[^()\s]*)*(?:\s\"[^\"]*\")?\)"
)
_TO_LEAVE_OUT = (_FIND_PUBLISHED, _TIME_ZONE, _READING_TIME, _BYLINE)
_LEADING_WORD = re.compile(r"(?i:^\W{0,5}on\b|\bdate\b)")


@dataclass(frozen=True, slots=True)
class _Dateline:
    """A date that a line gives on its own. `day` is 0 if it only names a month."""

    year: int
    month: int
    day: int
    is_published: bool = False
    """Whether its label says it is the published date."""


def _datelines(text: str) -> Iterator[_Dateline]:
    """Every dateline near the top of the text, in order."""
    shown, before = 0, ""
    for line in _LINE.finditer(text):
        seen = _as_seen(line[0][:LINE_CHARS])
        if not seen:
            continue
        if found := _press_release(seen) or _dateline(seen, before):
            yield found
        before = seen
        shown += len(seen)
        if shown >= TOP_CHARS:
            return


def _as_seen(line: str) -> str:
    """What a reader sees, where a link that isn't a date is only a separator."""

    def label_if_date(link: re.Match[str]) -> str:
        return link[1] if _FIND_DATE.search(link[1]) else "|"

    return visible_text(_LINK.sub(label_if_date, line).replace(_MARK, ""))


def _press_release(seen: str) -> _Dateline | None:
    """The date that opens a press release, if this line does."""
    match = _PRESS_RELEASE.match(_UPDATED_ON.sub(" ", seen))
    found = _parsed(match) if match else None
    return found if found is not None and found.day else None


def _dateline(seen: str, before: str) -> _Dateline | None:
    """The date this line gives, if that is all it does. `before` is the line before."""
    if len(seen) > DATELINE_CHARS:
        return None
    dates: list[_Dateline] = []

    def read(match: re.Match[str]) -> str:
        found = _parsed(match)
        if found is None:
            return match[0]
        dates.append(found)
        return _MARK

    rest = _ENDS_UPDATED.sub(" ", _UPDATED_ON.sub(" ", seen))
    rest = _WEEKDAY.sub(" ", _FIND_DATE.sub(read, rest))
    rest, times = _FIND_TIME.subn(" ", rest)
    if not dates or times > 1:  # From one time to another: an event.
        return None

    labelled = _PUBLISHED_ON.search(rest)
    for pattern in (*_TO_LEAVE_OUT, _LEADING_WORD):
        rest = pattern.sub(" ", rest)
    if any(c.isalnum() for c in rest):
        return None
    if labelled:
        found = dates[labelled.string.count(_MARK, 0, labelled.end()) - 1]
    elif len(set(dates)) == 1:
        found = dates[0]
    else:  # From one day to another.
        return None

    if labelled or _ENDS_PUBLISHED.search(before):
        return _Dateline(found.year, found.month, found.day, is_published=True)
    return None if _ENDS_ABOUT_SOMETHING_ELSE.search(before) else found


def _parsed(match: re.Match[str]) -> _Dateline | None:
    """The date in a match of `_DATE`, or None if it isn't real or reads two ways."""
    group = match.groupdict()
    for n in ("1", "2", "3"):
        if name := group[f"m{n}"]:
            month = _MONTH_NUMBERS[name[:3].lower()]
            day = int(group.get(f"d{n}") or 0)
            return _real_dateline(int(group[f"y{n}"]), month, day)
    if group["y4"]:
        return _real_dateline(int(group["y4"]), int(group["m4"]), int(group["d4"]))
    first, second = int(group["a5"]), int(group["b5"])
    if first <= 12 and second <= 12 and first != second:
        return None  # 04/02/2025 is in April or in February.
    month, day = sorted((first, second))
    return _real_dateline(int(group["y5"]), month, day)


def _real_dateline(year: int, month: int, day: int) -> _Dateline | None:
    return _Dateline(year, month, day) if _real_date(year, month, day or 1) else None


def _real_date(year: int, month: int, day: int) -> date | None:
    try:
        return date(year, month, day)
    except ValueError:
        return None
