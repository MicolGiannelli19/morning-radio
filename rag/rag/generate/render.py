"""Render (G4, G6): turn a draft into Markdown that can only cite the sources it was given.

The draft comes from an LLM that has read untrusted pages, so nothing in it is
trusted: an item that cites nothing, or a source the writer wasn't given, is
dropped, and a link the writer made up never becomes one.
"""

import re
from collections.abc import Sequence
from datetime import date
from typing import Protocol
from urllib.parse import quote, urlsplit

from rag.generate.models import Citation, Draft, DraftItem, Profile, RetrievedSource

# The frontend's Markdown (GFM) makes a link of any of these, and "&" can spell them.
_URL = re.compile(r"(?:https?://|www\.)\S*|\S+@\S+\.\S+", re.IGNORECASE)
_MARKDOWN = re.compile(r"([\\`*_\[\]<>#|~&])")


class Renderer(Protocol):
    def render(
        self,
        draft: Draft,
        sources: Sequence[RetrievedSource],
        *,
        profile: Profile,
        as_of: date,
    ) -> tuple[str, tuple[Citation, ...]]:
        """The briefing's Markdown, and the sources it cites in the order it cites them.

        Only `sources` are ever cited or linked to, whatever the draft says.
        """
        ...


class MarkdownRenderer:
    """One section per interest, then the sources. It calls nothing, so it runs offline."""

    def render(
        self,
        draft: Draft,
        sources: Sequence[RetrievedSource],
        *,
        profile: Profile,
        as_of: date,
    ) -> tuple[str, tuple[Citation, ...]]:
        numbers: dict[int, int] = {}
        items: dict[str, list[str]] = {interest: [] for interest in profile.interests}
        for section in draft.sections:
            for item in section.items:
                cites = list(dict.fromkeys(item.cites))
                given = bool(cites) and all(1 <= c <= len(sources) for c in cites)
                if section.interest in items and given and _plain(item.text):
                    for cite in cites:
                        numbers.setdefault(cite, len(numbers) + 1)
                    links = " ".join(
                        f"[[{numbers[c]}]]({_href(sources[c - 1].url)})" for c in cites
                    )
                    items[section.interest].append(_item(item, links))

        citations = tuple(
            Citation(
                number=number,
                source_id=sources[cite - 1].id,
                url=sources[cite - 1].url,
                title=sources[cite - 1].title,
                published_at=sources[cite - 1].published_at,
            )
            for cite, number in numbers.items()
        )
        quiet = [interest for interest, found in items.items() if not found]
        parts = [f"# Morning briefing, {_day(as_of)}"]
        for interest, found in items.items():
            if found:
                parts += [f"## {_plain(interest)}", "\n".join(found)]
        if quiet:
            parts.append(f"*No news for: {', '.join(map(_plain, quiet))}.*")
        if citations:
            parts += ["## Sources", "\n".join(map(_source_line, citations))]
        return "\n\n".join(parts) + "\n", citations


def _item(item: DraftItem, links: str) -> str:
    line = f"- {_plain(item.text)} {links}"
    why = _plain(item.why_it_matters)
    return f"{line} *Why it matters: {why}*" if why else line


def _source_line(citation: Citation) -> str:
    site = (urlsplit(citation.url).hostname or "").removeprefix("www.")
    title = _plain(citation.title) or _plain(site)
    link = f"[{title}]({_href(citation.url)})"
    return f"{citation.number}. {link}, {site}, {_day(citation.published_at)}"


def _day(day: date) -> str:
    return f"{day.day} {day:%B %Y}"


def _plain(text: str) -> str:
    """The text on one line, with no links and nothing Markdown would act on."""
    return _MARKDOWN.sub(r"\\\1", " ".join(_URL.sub("", text).split()))


def _href(url: str) -> str:
    """The URL with the characters that would end a Markdown link encoded."""
    return quote(url, safe="%/:?#@!$&'*+,;=~-._[]")
