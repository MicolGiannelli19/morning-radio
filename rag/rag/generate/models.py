"""The records Generate works with: a Profile in, a Briefing out, and the steps between."""

from dataclasses import dataclass
from datetime import date


@dataclass(frozen=True, slots=True)
class Profile:
    position: str
    interests: tuple[str, ...]
    location: str


@dataclass(frozen=True, slots=True)
class RetrievedSource:
    """One source chosen for a briefing, with what the writer is shown of it."""

    id: str
    url: str
    title: str
    published_at: date
    summary: str
    interests: tuple[str, ...]
    """The interests it was found for, in the profile's order."""
    chunks: tuple[str, ...]
    """Its best-matching chunks, best first."""


@dataclass(frozen=True, slots=True)
class DraftItem:
    text: str
    why_it_matters: str
    cites: tuple[int, ...]
    """Positions in the list of sources the writer was given, counted from 1."""


@dataclass(frozen=True, slots=True)
class DraftSection:
    interest: str
    items: tuple[DraftItem, ...]


@dataclass(frozen=True, slots=True)
class Draft:
    """What the writer wrote. It is untrusted until `render` has checked it."""

    sections: tuple[DraftSection, ...]


@dataclass(frozen=True, slots=True)
class Citation:
    number: int
    source_id: str
    url: str
    title: str
    published_at: date


@dataclass(frozen=True, slots=True)
class Briefing:
    as_of: date
    profile: Profile
    """The profile it was built from (G7)."""
    markdown: str
    citations: tuple[Citation, ...]
