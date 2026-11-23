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
    rows, and a short line that holds a date, is part of wrapped text, or is a
    sentence of its own. Only `http` and `https` links are left in the text.

    A line that could be either stays: leftover clutter costs a few tokens, but
    text that was dropped can't be found again.
    """

    def __init__(self, site_rules: Mapping[str, SiteRules] | None = None) -> None:
        """`site_rules` are by domain, as `domain_of` spells it, and cover its subdomains."""
        self._site_rules = dict(site_rules or {})
        self.version = "+".join(
            [
                "line-rules-2",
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

# Quotes and dashes from a page written in Windows-1252 but declared as Latin-1
# or UTF-8: they arrive as control characters, so a line of ordinary prose looks
# garbled. Only these, because the rest of the range is what the sample's
# garbled brochure is made of (… Œ ƒ), and those lines are not text.
_WINDOWS_1252_PUNCTUATION = {
    0x82: "\u201a",  # ‚
    0x84: "\u201e",  # „
    0x8B: "\u2039",  # ‹
    0x91: "\u2018",  # ‘
    0x92: "\u2019",  # ’
    0x93: "\u201c",  # “
    0x94: "\u201d",  # ”
    0x96: "\u2013",  # –
    0x97: "\u2014",  # —
    0x9B: "\u203a",  # ›
}

SHORT_LINE = 20
"""Lines narrower than this are very short: menu entries, buttons, page numbers."""

CLUTTER_LINE = 600
"""Longer lines are never cookie or newsletter text: they say more than that."""

BANNER_TAIL = 40
"""After its buttons or its form, a banner line says at most this much more.

News that quotes a banner carries on past it, to who said it and what it means.
"""

BANNER_SENTENCE = 60
"""A banner's own sentence is at most this wide, unless it speaks to the reader."""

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
_BANNER_END = rf"[^.!?\n]{{0,{BANNER_TAIL}}}[.!?]?$"
"""What a line may still say after its buttons or its form, and no more."""

_COOKIE_OR_NEWSLETTER = re.compile(
    r"\bwe.d like to set\b.{0,30}\bcookies\b"
    r"|\btechnologies like cookies\b"
    # A cookie table says "this cookie is set by"; "the cookie is set by" is also
    # how an article explains one.
    r"|\bthis cookies? (?:is|are|name is) (?:set|used|associated)\b"
    r"|\bsets (?:this|the) cookies?\b"
    r"|\b(?:change|manage|close|your) (?:your )?cookies? (?:settings|preferences)\b"
    rf"|^(?:accept|reject|allow|manage|decline|click to accept)\b.{{0,30}}\bcookies{_BANNER_END}"
    r"|^you have (?:accepted|rejected)\b.{0,30}\bcookies\b"
    r"|^the technical storage or access is\b"
    # What a consent category does on this site, in the present. News about the
    # same cookies says they "are being phased out" or "are the target of".
    rf"|^(?:these|{_CONSENT}) cookies (?:are (?:[a-z]+ly )?(?:used|necessary|essential"
    r"|required|set|placed)|helps?|enables?|allows?|may be (?:set|used)|tracks?)\b"
    rf"|^{_CONSENT} cookies$"
    r"|^cookies? (?:list|report|details|policy|settings|preferences|consent)$"
    r"|^cookies on \S+$"
    # A form asks the reader to subscribe *to* or *for* something, and stops
    # there. "Sign up rates ... doubled" and "Subscribe to our newsletter
    # campaigns grew" carry on into a sentence about the form.
    rf"|^(?:subscribe|sign[ -]?up|register)[ \t]+(?:to|for)\b[^.!?\n]{{0,{BANNER_TAIL}}}"
    rf"\b(?:newsletters?|e-?mails?|inbox|alerts|updates)\b{_BANNER_END}"
    rf"|\b(?:subscribe|sign[ -]?up) (?:to|for) our\b[^.!?\n]{{0,{BANNER_TAIL}}}"
    rf"\b(?:newsletters?|mailing list)\b{_BANNER_END}"
    # A promise of a newsletter ends the line. In news the inbox is the middle
    # of a sentence: "delivered straight to your inbox by a botnet, police said".
    r"|\b(?:delivered|sent|straight)\b[^.!?\n]{0,30}\b(?:in)?to your inbox\b[.!?]?$"
    r"|^(?:e-?mail )?newsletters?$",
    re.I,
)

# Two more shapes are also how news reports on a banner, so each needs a second
# condition that a report doesn't meet.
_WE_USE_COOKIES = re.compile(
    r"\b(?:we|(?:this|our) (?:web)?site)(?: also| may)? (?:use|store)s?\b"
    r".{0,60}\bcookies\b",
    re.I,
)
_ADDRESSES_THE_READER = re.compile(r"\b(?:you|your)\b", re.I)
"""A banner speaks to the reader. News about a banner speaks about it."""

_BY_USING_THE_SITE = re.compile(
    r"^by (?:clicking|continuing|using)\b.*\bcookies?\b", re.I
)
_THE_READER_AGREES = re.compile(
    # No closing \b: a banner says "you agree", "you are agreeing", "you consented".
    r"\byou\b[^.!?\n]{0,40}\b(?:agree|consent|accept|acknowledg)",
    re.I,
)


def _is_cookie_or_newsletter(seen: str) -> bool:
    """Whether what a reader sees on the line is a cookie banner or a newsletter form.

    "We use cookies" and "By continuing ..." are also how news reports on a
    banner, so each has to meet a second condition that a report doesn't: the
    first is a short sentence or speaks to the reader, the second asks the
    reader to agree.
    """
    return bool(
        _COOKIE_OR_NEWSLETTER.search(seen)
        or (
            _WE_USE_COOKIES.search(seen)
            and (_width(seen) <= BANNER_SENTENCE or _ADDRESSES_THE_READER.search(seen))
        )
        or (_BY_USING_THE_SITE.search(seen) and _THE_READER_AGREES.search(seen))
    )


_SENTENCE_END = (".", "!", "?", ":", ";", "…", "。", "！", "？", "؟", "।")
_FULL_STOP = tuple(e for e in _SENTENCE_END if e not in (":", ";"))
"""What finishes a sentence. A colon or a semicolon only leads into the next one."""


def _is_a_short_sentence(seen: str) -> bool:
    """Whether a short line is a sentence of its own, as "He resigned." is.

    A page number or a footnote marker also ends in a full stop, so the line
    has to have a word in it too.
    """
    return seen.endswith(_FULL_STOP) and any(c.isalpha() for c in seen)


def _tidy(text: str) -> str:
    """Readable text with no iframes or images, and each link on one line."""
    text = text.replace("\r\n", "\n").replace("\r", "\n").replace("\f", "\n")
    text = "\n".join(_readable(line) for line in text.split("\n"))
    text = _BREAK_TAG.sub(" ", _IFRAME.sub("", text))
    return _LINK.sub(_on_one_line, _IMAGE.sub("", text))


def _readable(line: str) -> str:
    """The line with its quotes and dashes mended, or nothing if it is garbled."""
    line = line.translate(_WINDOWS_1252_PUNCTUATION)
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
    if len(seen) <= CLUTTER_LINE and _is_cookie_or_newsletter(seen):
        return "clutter"
    if _HEADING.match(line) or _TABLE_ROW.match(line):
        return "structure"
    if _width(seen) >= SHORT_LINE or _is_a_short_sentence(seen):
        return "text"
    # Not in `seen`: the "5." of "5. Mai 2025" looks like a list marker.
    return "structure" if _DATE.search(_LINK.sub(r"\1", line)) else "short"


def _kinds_of(lines: list[str]) -> list[_Kind]:
    """Each line's kind, in one pass over the page.

    A short list item is text when a line ending in a colon leads into its
    list: the colon promises the list, so even a list of only short items is
    not a menu. Only a line that is kept on its own can promise one, so
    "Menu:" doesn't save the menu under it. Blank and clutter lines are passed
    over, and so are the items themselves; any other line ends the promise.
    """
    kinds = [_kind_of(line) for line in lines]
    promised_a_list = False
    for i, line in enumerate(lines):
        if kinds[i] in ("blank", "clutter"):
            continue
        if not _LIST_ITEM.match(line):
            promised_a_list = kinds[i] in ("text", "structure") and visible_text(
                line
            ).endswith(":")
        elif promised_a_list and kinds[i] == "short":
            kinds[i] = "text"
    return kinds


def _kept_lines(lines: list[str]) -> list[str]:
    lines = [line.rstrip().rstrip("\\").rstrip() for line in lines]
    kinds = _kinds_of(lines)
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
