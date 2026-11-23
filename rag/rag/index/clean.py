"""Clean (I2): strip page clutter so mostly the article body is left (decision 13).

The content hash is taken from the cleaned text, so a change of cleaner can
change hashes. That is why every record keeps the `version` that cleaned it.
"""

import hashlib
import re
import unicodedata
from collections.abc import Callable, Iterable, Mapping
from dataclasses import dataclass
from typing import Literal, Protocol

from rag.index.urls import domain_of


class Cleaner(Protocol):
    version: str
    """Changes whenever the same text could be cleaned differently."""

    def clean(self, text: str, *, url: str) -> str:
        """The text without page clutter. `url` says which site's rules apply."""
        ...


class PassThroughCleaner:
    """Offline fake: returns the text unchanged."""

    version = "passthrough-0"

    def clean(self, text: str, *, url: str) -> str:
        del url
        return text


@dataclass(frozen=True, slots=True)
class SiteRules:
    """What one site needs before the line rules, for clutter they can't recognise."""

    version: str
    apply: Callable[[str], str]


class LineRuleCleaner:
    """Judges each line on its own and on the lines next to it.

    Goes: links and images with nothing else on the line, iframes, cookie and
    newsletter text, garbled lines, and very short lines. Stays: headings, table
    rows, and a short line that holds a date or is part of wrapped text. Only
    `http` and `https` links are left in the text.
    """

    def __init__(self, site_rules: Mapping[str, SiteRules] | None = None) -> None:
        """`site_rules` are by domain, as `domain_of` spells it, and cover its subdomains."""
        self._site_rules = dict(site_rules or {})
        self.version = "+".join(
            [
                "line-rules-1",
                *(f"{d}:{r.version}" for d, r in sorted(self._site_rules.items())),
            ]
        )

    def clean(self, text: str, *, url: str) -> str:
        labels = domain_of(url).split(".")
        for i in range(len(labels)):
            if rules := self._site_rules.get(".".join(labels[i:])):
                text = rules.apply(text)
                break
        kept = "\n".join(_kept_lines(_tidy(text).split("\n")))
        return _spaced(_web_links_only(kept))


def content_hash(cleaned_text: str) -> str:
    """How a change is detected: a hash of the cleaned text, so clutter-only changes don't count."""
    return hashlib.sha256(cleaned_text.encode()).hexdigest()


def visible_text(text: str) -> str:
    """What a reader sees: link text without its URL, and no images or Markdown markers."""
    return _MARKERS.sub("", _LINK.sub(r"\1", _IMAGE.sub("", text))).strip()


def body_length(cleaned_text: str) -> int:
    """How many letters and digits there are outside the headings.

    Headings don't count, because the menus and empty sections of a page whose
    article wasn't found still have them.
    """
    body = "\n".join(
        line for line in cleaned_text.split("\n") if not _HEADING.match(line)
    )
    return _width(c for c in visible_text(body) if c.isalnum())


def _width(characters: Iterable[str]) -> int:
    """Length in Latin letters. A Chinese or Japanese character says about twice as much."""
    return sum(2 if unicodedata.east_asian_width(c) in "WF" else 1 for c in characters)


# Markdown. Pages are untrusted, so every pattern must stay linear on hostile text:
# possessive quantifiers (`*+`) never try again, and a label can't start at `\[`.

_LABEL = r"(?<!\\)\[((?:\\[^\n]|\\\n|\n(?![ \t]*\n)|[^\[\]\\\n])*+)\]"
_TARGET = (
    r"\([ \t]*+(?:<[^<>\n]*+>|(?:[^()\s]|\([^()\s]*+\))*+)"
    r"(?:[ \t]++(?:\"[^\"\n]*+\"|'[^'\n]*+'))?+[ \t]*+\)"
)
_LINK = re.compile(_LABEL + _TARGET)
_IMAGE = re.compile("!" + _LABEL + _TARGET)
_SAFE_TARGET = re.compile(r"\([ \t]*<?https?://", re.IGNORECASE)
_UNSAFE_OPENING = re.compile(r"\](?=\((?![ \t]*<?https?://))", re.IGNORECASE)
_UNSAFE_AUTOLINK = re.compile(r"<(?!https?:)[a-z][a-z0-9+.-]*+:[^<>\n]*+>", re.I)
_UNSAFE_DEFINITION = re.compile(
    r"^[ \t]{0,3}\[[^\[\]\n]++\]:[ \t]*+(?!<?https?://)[^\s:&]*+[:&]\S[^\n]*+$",
    re.I | re.M,
)
_IFRAME = re.compile(
    r"\[iframe\]" + _TARGET + r"|<iframe\b[^<>]*+>|</iframe[ \t]*>", re.I
)
_BREAK_TAG = re.compile(r"<br[ \t]*/?>", re.I)
_MARKERS = re.compile(r"^[ \t]*(?:(?:[-*+>#]+|\d+[.)])[ \t]+)+|[*_`\\]", re.M)
_HEADING = re.compile(r"[ \t]*#{1,6}[ \t]")
_LIST_ITEM = re.compile(r"[ \t]*(?:[-*+]|\d+[.)])[ \t]+")
_TABLE_ROW = re.compile(r"[ \t]*\|")
_TABLE_RULE = re.compile(r"[ \t]*\|[ \t]*:?-{3,}")

# Control characters, apart from tabs and other white space found in ordinary text.
_CONTROL = re.compile(r"[\x00-\x08\x0e-\x1f\x7f-\x9f]")
GARBLED_SHARE = 0.02
"""A line with at least this share of control characters is garbled. Below it, they are strays."""

SHORT_LINE = 20
"""Lines narrower than this are very short: menu entries, buttons, page numbers."""

CLUTTER_LINE = 600
"""Longer lines are never cookie or newsletter text: they say more than that."""

_DATE = re.compile(
    r"\b(?:"
    r"\d{1,2}(?:st|nd|rd|th)?\.?\s+[^\W\d_]{3,}\.?,?\s+20\d\d"  # 5 May 2025
    r"|[^\W\d_]{3,}\.?\s+\d{1,2}(?:st|nd|rd|th)?,?\s+20\d\d"  # May 5, 2025
    r"|(?:jan|feb|mar|apr|may|jun|jul|aug|sep|oct|nov|dec)[a-z]*\.?,?\s+20\d\d"
    r"|20\d\d[./-]\d{1,2}[./-]\d{1,2}|\d{1,2}[./-]\d{1,2}[./-]20\d\d"
    r")\b",
    re.I,
)

# English only: other languages and sites need their own rules (SiteRules). Each
# pattern has to say what a banner or form says, so news about cookies survives.
_CONSENT = (
    r"(?:strictly necessary|necessary|essential|functional|performance|targeting"
    r"|advertis(?:ing|ement)|marketing|analytic(?:s|al)|preference|social media)"
)
_COOKIE_OR_NEWSLETTER = re.compile(
    r"\b(?:we|(?:this|our) (?:web)?site)(?: also| may)? (?:use|store)s?\b.{0,60}\bcookies\b"
    r"|\bwe.d like to set\b.{0,30}\bcookies\b"
    r"|\btechnologies like cookies\b"
    r"|\b(?:this|the) cookies? (?:is|are|name is) (?:set|used|associated)\b"
    r"|\bsets (?:this|the) cookies?\b"
    r"|\b(?:change|manage|close|your) (?:your )?cookies? (?:settings|preferences)\b"
    r"|^(?:accept|reject|allow|manage|decline|click to accept)\b.{0,30}\bcookies"
    r"|^you have (?:accepted|rejected)\b.{0,30}\bcookies\b"
    r"|^by (?:clicking|continuing|using)\b.*\bcookies?\b"
    r"|^the technical storage or access is\b"
    rf"|^(?:these|{_CONSENT}) cookies (?:are|help|enable|allow|may be|track)\b"
    rf"|^{_CONSENT} cookies$"
    r"|^cookies? (?:list|report|details|policy|settings|preferences|consent)$"
    r"|^cookies on \S+$"
    r"|^(?:subscribe|sign[ -]?up|register)\b.*\b(?:newsletters?|e-?mails?|inbox|alerts|updates)\b"
    r"|\b(?:subscribe|sign[ -]?up) (?:to|for) our\b.*\b(?:newsletters?|mailing list)\b"
    r"|\b(?:delivered|sent)\b.{0,30}\bto your inbox\b|\bstraight (?:in)?to your inbox\b"
    r"|^(?:e-?mail )?newsletters?$",
    re.I,
)

_SENTENCE_END = (".", "!", "?", ":", ";", "…", "。", "！", "？", "؟", "।")


def _tidy(text: str) -> str:
    """Readable text with no iframes or images, and each link on one line."""
    text = text.replace("\r\n", "\n").replace("\r", "\n").replace("\f", "\n")
    text = "\n".join(_readable(line) for line in text.split("\n"))
    text = _BREAK_TAG.sub(" ", _IFRAME.sub("", text))
    return _LINK.sub(_on_one_line, _IMAGE.sub("", text))


def _readable(line: str) -> str:
    strays = len(_CONTROL.findall(line))
    if strays and strays >= GARBLED_SHARE * len(line):
        return ""
    return _CONTROL.sub("", line)


def _on_one_line(link: re.Match[str]) -> str:
    label = " ".join(link[1].replace("\\\n", " ").split())
    return f"[{label}]{_target_of(link)}" if label else ""


def _target_of(link: re.Match[str]) -> str:
    return link[0][link.end(1) - link.start() + 1 :]


def _web_links_only(text: str) -> str:
    """The text of any other link stays. This comes last, so a bar of them is still links."""
    text = _LINK.sub(
        lambda link: link[0] if _SAFE_TARGET.match(_target_of(link)) else link[1], text
    )
    text = _UNSAFE_AUTOLINK.sub("", _UNSAFE_DEFINITION.sub("", text))
    # Whatever is left that a Markdown reader could still take for an unsafe link.
    return _UNSAFE_OPENING.sub("] ", text)


_Kind = Literal["blank", "clutter", "structure", "text", "short"]


def _kind_of(line: str) -> _Kind:
    if not line.strip():
        return "blank"
    seen = visible_text(line)
    if not any(c.isalnum() for c in seen):
        return "structure" if _TABLE_RULE.match(line) else "clutter"
    if not any(c.isalnum() for c in _MARKERS.sub("", _LINK.sub("", line))):
        return "clutter"
    if len(seen) <= CLUTTER_LINE and _COOKIE_OR_NEWSLETTER.search(seen):
        return "clutter"
    if _HEADING.match(line) or _TABLE_ROW.match(line):
        return "structure"
    if _width(seen) >= SHORT_LINE:
        return "text"
    # Not in `seen`: the "5." of "5. Mai 2025" looks like a list marker.
    return "structure" if _DATE.search(_LINK.sub(r"\1", line)) else "short"


def _kept_lines(lines: list[str]) -> list[str]:
    lines = [line.rstrip().rstrip("\\").rstrip() for line in lines]
    kinds = [_kind_of(line) for line in lines]
    return [
        line
        for i, (line, kind) in enumerate(zip(lines, kinds, strict=True))
        if kind != "clutter" and (kind != "short" or _belongs(lines, kinds, i))
    ]


def _belongs(lines: list[str], kinds: list[_Kind], i: int) -> bool:
    """Whether a short line is part of the text next to it.

    A line wrapped from the one before, or one that the next line carries on,
    touches it with no blank line between. A short list item belongs to a list
    that has a longer item next to it, and a list of only short ones is a menu.
    """
    if _LIST_ITEM.match(lines[i]):
        before = next((j for j in range(i - 1, -1, -1) if kinds[j] != "blank"), i)
        after = next((j for j in range(i + 1, len(lines)) if kinds[j] != "blank"), i)
        return any(
            kinds[j] == "text" and _LIST_ITEM.match(lines[j]) for j in (before, after)
        )
    if i > 0 and kinds[i - 1] == "text":
        if not visible_text(lines[i - 1]).endswith(_SENTENCE_END):
            return True
    if i + 1 < len(lines) and kinds[i + 1] == "text":
        return visible_text(lines[i + 1])[:1].islower()
    return False


def _spaced(text: str) -> str:
    """At most one blank line between paragraphs."""
    return re.sub(r"\n{3,}", "\n\n", text).strip()
