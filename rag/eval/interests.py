"""The eval interests: the profiles every RAG eval is scored on, each tagged by the kind of edge case it tests.

`sets/interests.json` is the list itself, with no labels yet. Once sources can be
fetched and facts extracted (Epics 2-4), each case gets its graded sources and
becomes a case of the retrieval eval. `sets/examples/retrieval.json` shows that
labelled shape with made-up sources. `sets/source-candidates.json` holds the
hand-picked, graded Wikipedia sources for each case, and `sets/sources.json` their
text, fetched once by a local throwaway script until the connector exists. None
of these files holds real listener details.
"""

import json
from collections.abc import Mapping
from dataclasses import dataclass
from datetime import date
from enum import StrEnum
from pathlib import Path
from typing import Any, Literal

from eval.sets import SETS_DIR

INTERESTS_PATH = SETS_DIR / "interests.json"
CANDIDATES_PATH = SETS_DIR / "source-candidates.json"
EXAMPLES_DIR = SETS_DIR / "examples"

FORMATS = ("radio_script", "written_briefing")
FRESHNESSES = ("recent", "timeless")
GRADES = (0, 1, 2)


class Kind(StrEnum):
    """The kind of edge case a case tests, so an eval can score each kind on its own."""

    AMBIGUOUS = "ambiguous"
    SAME_INTEREST = "same_interest"
    BROAD_VS_NARROW = "broad_vs_narrow"
    RARE = "rare"
    TOPICAL_DRIFT = "topical_drift"
    MIXED_PROFILE = "mixed_profile"
    FRESHNESS = "freshness"
    MESSY_INPUT = "messy_input"
    NO_GOOD_ANSWER = "no_good_answer"


@dataclass(frozen=True, slots=True)
class EvalProfile:
    """What the product would see: a profile as a listener would fill it in."""

    location: str
    interests: tuple[str, ...]
    format: str
    freshness: str
    position: str | None = None
    """The listener's job, if they give one. A show is a small podcast for anyone, so it is never needed."""


@dataclass(frozen=True, slots=True)
class Meaning:
    """What the listener meant by one interest. The product never sees it: it is what the case is judged against."""

    means: str
    not_: tuple[str, ...]
    """Meanings that would be hard negatives, such as American football for soccer."""


@dataclass(frozen=True, slots=True)
class SourceLabel:
    source_id: str
    grade: int
    """0 not relevant, 1 related, 2 spot on."""
    hard_negative: bool


@dataclass(frozen=True, slots=True)
class InterestCase:
    id: str
    kind: Kind
    split: Literal["dev", "test"]
    profile: EvalProfile
    meanings: Mapping[str, Meaning]
    tests: str
    """What the case checks, in a sentence."""
    as_of: date | None
    """The date the show is made on. Needed for a recent show, whose window ends on it."""
    expect_nothing: bool
    """The right answer is no facts at all: an empty window, or an interest no source covers."""
    same_as: str | None
    """The id of a case that is the same interest in other words."""
    sources: tuple[SourceLabel, ...]
    """The graded sources for the case. Empty until the set is labelled."""


@dataclass(frozen=True, slots=True)
class SourceCandidate:
    """A source picked by hand for a case, graded, and waiting to be fetched through its connector."""

    title: str
    url: str
    grade: int
    hard_negative: bool
    interest: str | None
    """The profile interest it is graded for, in a case with several. None when the case has one."""


def load_source_candidates(path: Path) -> dict[str, tuple[SourceCandidate, ...]]:
    """Each case's source candidates, by case id."""
    return {
        case_id: tuple(_parse_candidate(case_id, raw) for raw in sources)
        for case_id, sources in json.loads(path.read_text()).items()
    }


def load_interests(path: Path) -> list[InterestCase]:
    return [parse_interest_case(raw) for raw in json.loads(path.read_text())]


def parse_interest_case(raw: Mapping[str, Any]) -> InterestCase:
    case_id = raw["id"]
    profile = _parse_profile(case_id, raw["profile"])
    meanings = {
        interest: Meaning(means=meaning["means"], not_=tuple(meaning.get("not", ())))
        for interest, meaning in raw["meanings"].items()
    }
    if missing := [i for i in profile.interests if i not in meanings]:
        raise ValueError(f"{case_id}: no intended meaning for {missing}.")
    as_of = date.fromisoformat(raw["as_of"]) if "as_of" in raw else None
    if profile.freshness == "recent" and as_of is None:
        raise ValueError(f"{case_id}: a recent show needs an as-of date.")
    split = raw["split"]
    if split not in ("dev", "test"):
        raise ValueError(f"{case_id}: unknown split {split!r}.")
    return InterestCase(
        id=case_id,
        kind=Kind(raw["kind"]),
        split=split,
        profile=profile,
        meanings=meanings,
        tests=raw["tests"],
        as_of=as_of,
        expect_nothing=raw.get("expect_nothing", False),
        same_as=raw.get("same_as"),
        sources=tuple(_parse_label(case_id, s) for s in raw.get("sources", ())),
    )


def _parse_profile(case_id: str, raw: Mapping[str, Any]) -> EvalProfile:
    if raw["format"] not in FORMATS:
        raise ValueError(f"{case_id}: unknown format {raw['format']!r}.")
    if raw["freshness"] not in FRESHNESSES:
        raise ValueError(f"{case_id}: unknown freshness {raw['freshness']!r}.")
    return EvalProfile(
        position=raw.get("position"),
        location=raw["location"],
        interests=tuple(raw["interests"]),
        format=raw["format"],
        freshness=raw["freshness"],
    )


def _parse_label(case_id: str, raw: Mapping[str, Any]) -> SourceLabel:
    if raw["grade"] not in GRADES:
        raise ValueError(f"{case_id}: grade {raw['grade']!r} is not 0, 1 or 2.")
    return SourceLabel(
        source_id=raw["source_id"],
        grade=raw["grade"],
        hard_negative=raw["hard_negative"],
    )


def _parse_candidate(case_id: str, raw: Mapping[str, Any]) -> SourceCandidate:
    if raw["grade"] not in GRADES:
        raise ValueError(f"{case_id}: grade {raw['grade']!r} is not 0, 1 or 2.")
    return SourceCandidate(
        title=raw["title"],
        url=raw["url"],
        grade=raw["grade"],
        hard_negative=raw["hard_negative"],
        interest=raw.get("interest"),
    )
