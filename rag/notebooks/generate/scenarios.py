"""What the Generate notebooks share: the profiles, one small index, and a made-up embedder.

Generate reads what Index stored, so each notebook first indexes
`mock_data/sources.json` with the real Index pipeline, offline.
"""

import json
import math
import re
from collections.abc import Mapping, Sequence
from datetime import date
from pathlib import Path
from typing import Any
from urllib.parse import urlsplit

from brief.cli import stand_in_index_pipeline
from brief.clock import one_month_before
from notebooks.show import table
from rag.embed import Embedder, FakeEmbedder
from rag.generate.models import Draft, DraftItem, DraftSection, Profile, RetrievedSource
from rag.generate.retrieve import InterestRetriever
from rag.index.enrich import Enricher
from rag.index.loaders import JsonFileLoader
from rag.index.pipeline import IndexPipeline
from rag.index.urls import normalise_url

MOCK_DATA = Path(__file__).parent / "mock_data"
AS_OF = date(2025, 5, 6)
"""The newest date in the sample, as for `brief generate`'s demo."""

WINDOW_START = one_month_before(AS_OF)
"""The oldest a source may be, which `brief generate` sets the same way."""

WORD_COUNT_MIN_SCORE = 0.3
"""How similar a chunk must be to an interest with `WordCountEmbedder`, as `brief` sets one per model."""

WORD_LISTS: dict[str, tuple[str, ...]] = {
    "ai": ("ai", "artificial", "intelligen", "llm"),
    "startups": ("startup", "founder"),
    "investors": ("venture", "vc", "investor", "invest"),
    "funding": ("fund", "raise", "capital", "series"),
    "software": ("saas", "software", "subscription", "pricing", "usage"),
    "products": ("product",),
    "health": ("health", "medic", "patient", "clinic", "care"),
    "telemedicine": ("telemed", "telehealth", "virtual"),
    "drugs": ("drug", "pharma", "prescription"),
    "disease": ("vaccin", "disease", "infect", "measles"),
    "equity": ("equit", "inequal", "divers", "disadvantaged"),
    "government": ("govern", "polic", "executive", "congress", "federal", "state"),
    "reform": ("reform", "expansion"),
    "public": ("public",),
    "data": ("data", "statistic"),
    "innovation": ("innovat", "research"),
    "travel": ("tour", "travel", "vacation"),
}

HASH_DIMENSIONS = 8
HASH_WEIGHT = 0.01
"""Small, so one matching word outweighs the hash and the counts decide the scores."""


class WordCountEmbedder:
    """Made up for these notebooks: how often each list's words appear, as a unit vector.

    It sees words, not meaning, so "AI" and "machine learning" are only close if both
    are in its lists. Unlike `FakeEmbedder`, a page about an interest scores well
    against it, so the offline scenarios find what a reader would expect. The live
    cells use the real model instead.

    It keeps the `Embedder` contract (`tests/test_embed.py`): a small hash of the
    text, from `FakeEmbedder`, follows the counts, so a text with none of the words
    still gets a unit vector, and different texts never share one.
    """

    model = "word-counts"
    dimensions = len(WORD_LISTS) + HASH_DIMENSIONS

    def embed(self, texts: Sequence[str]) -> list[list[float]]:
        hashes = FakeEmbedder(HASH_DIMENSIONS).embed(texts)
        return [self._vector(text, h) for text, h in zip(texts, hashes, strict=True)]

    def _vector(self, text: str, hashed: list[float]) -> list[float]:
        words = re.findall(r"[a-z]+", text.lower())
        counts = [
            sum(1 for word in words for stem in stems if _matches(word, stem))
            for stems in WORD_LISTS.values()
        ]
        raw = [*counts, *(HASH_WEIGHT * x for x in hashed)]
        norm = math.sqrt(sum(x * x for x in raw))
        return [x / norm for x in raw]


def _matches(word: str, stem: str) -> bool:
    """A short stem is a whole word, so "ai" doesn't match "aims"."""
    return word == stem if len(stem) < 4 else word.startswith(stem)


def profiles() -> dict[str, Profile]:
    """The task's two profiles (`task.md`), by user id."""
    raw = json.loads((MOCK_DATA / "profiles.json").read_text(encoding="utf-8"))
    return {
        user: Profile(
            position=p["position"],
            interests=tuple(p["interests"]),
            location=p["location"],
        )
        for user, p in raw.items()
    }


def indexed(
    embedder: Embedder | None = None, enricher: Enricher | None = None
) -> IndexPipeline:
    """`mock_data/sources.json` run through Index on `AS_OF`, into in-memory stores."""
    pipeline = stand_in_index_pipeline(
        embedder=embedder or WordCountEmbedder(), enricher=enricher
    )
    pipeline.run(JsonFileLoader(MOCK_DATA / "sources.json"), as_of=AS_OF)
    return pipeline


def names(pipeline: IndexPipeline) -> dict[str, str]:
    """Each indexed source's id, mapped to its `ref_id` in `mock_data/sources.json`."""
    loader = JsonFileLoader(MOCK_DATA / "sources.json")
    return {
        record.id: raw.ref_id
        for raw in loader.load()
        if (record := pipeline.records.get_by_url(normalise_url(raw.url)))
    }


def retriever(pipeline: IndexPipeline, min_score: float) -> InterestRetriever:
    """The real retriever, over what `pipeline` indexed, with its embedder."""
    return InterestRetriever(
        embedder=pipeline.embedder,
        records=pipeline.records,
        vectors=pipeline.vectors,
        min_score=min_score,
    )


def site(url: str) -> str:
    return (urlsplit(url).hostname or "").removeprefix("www.")


def sources_table(sources: Sequence[RetrievedSource], name: dict[str, str]) -> str:
    """The sources as the writer is given them, numbered from 1."""
    return table(
        ["#", "source", "published", "found for"],
        [
            [
                n,
                f"`{name[s.id]}` · {site(s.url)}",
                str(s.published_at),
                ", ".join(s.interests),
            ]
            for n, s in enumerate(sources, start=1)
        ],
    )


def draft_table(
    draft: Draft, sources: Sequence[RetrievedSource], name: dict[str, str]
) -> str:
    """Each item of a draft, with what its numbers point at among `sources`."""

    def cited(number: int) -> str:
        given = 1 <= number <= len(sources)
        return (
            f"{number} `{name[sources[number - 1].id]}`"
            if given
            else f"{number} **not given**"
        )

    return table(
        ["section", "text", "why it matters", "cites"],
        [
            [
                section.interest,
                item.text,
                item.why_it_matters,
                ", ".join(map(cited, item.cites)) or "**nothing**",
            ]
            for section in draft.sections
            for item in section.items
        ],
        cut=["text", "why it matters"],
    )


def draft_from(raw: Mapping[str, Any]) -> Draft:
    """A draft written out as JSON, as the writer's answer is."""
    return Draft(
        sections=tuple(
            DraftSection(
                interest=section["interest"],
                items=tuple(
                    DraftItem(
                        text=item["text"],
                        why_it_matters=item["why_it_matters"],
                        cites=tuple(item["cites"]),
                    )
                    for item in section["items"]
                ),
            )
            for section in raw["sections"]
        )
    )
