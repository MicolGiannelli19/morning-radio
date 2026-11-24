"""The whole sample, which is not committed: skipped where the file isn't there, as in CI."""

import json
import re
from collections import Counter
from datetime import date
from pathlib import Path

import pytest

from brief.cli import stand_in_index_pipeline
from rag.index.clean import LineRuleCleaner
from rag.index.dates import RuleDater
from rag.index.loaders import JsonFileLoader
from rag.index.models import RawSource
from rag.index.urls import normalise_url
from tests.index.cases import FILE

SAMPLE = Path(__file__).parents[3] / "sample-data" / "sources_06-05-25.json"

pytestmark = pytest.mark.skipif(not SAMPLE.exists(), reason="no sample file")


@pytest.fixture(scope="module")
def sources() -> list[RawSource]:
    return list(JsonFileLoader(SAMPLE).load())


def cleaned(sources: list[RawSource], url_part: str) -> list[str]:
    [source] = [s for s in sources if url_part in s.url]
    return LineRuleCleaner().clean(source.text, url=source.url).split("\n")


def test_each_duplicate_url_becomes_one_source_and_a_second_run_skips_everything(
    sources: list[RawSource],
) -> None:
    pipeline = stand_in_index_pipeline()
    copies = Counter(normalise_url(s.url) for s in sources)
    assert sum(n == 2 for n in copies.values()) == 5

    first = pipeline.run(JsonFileLoader(SAMPLE), as_of=date(2025, 5, 6)).counts
    second = pipeline.run(JsonFileLoader(SAMPLE), as_of=date(2025, 5, 6)).counts

    assert first.loaded == 273
    assert first.statuses["skipped"] == 5
    assert all(pipeline.records.get_by_url(url) is not None for url in copies)
    assert second.statuses == {"skipped": 273}


def test_how_many_sources_each_rule_dates(sources: list[RawSource]) -> None:
    def dated_by(some: list[RawSource]) -> Counter[str]:
        cleaner, dater = LineRuleCleaner(), RuleDater()
        found = (
            dater.find_date(
                s,
                cleaned_text=cleaner.clean(s.text, url=s.url),
                as_of=date(2025, 5, 6),
            )
            for s in some
        )
        return Counter(finding.method if finding else "undated" for finding in found)

    # The title of a document is its URL, and no other source's is.
    documents = [s for s in sources if s.title == s.url]
    assert dated_by(sources) == {"url": 32, "text": 103, "undated": 138}
    assert dated_by(documents) == {"url": 3, "text": 3, "undated": 11}


def test_the_title_of_the_medrxiv_pdf_survives_in_full(
    sources: list[RawSource],
) -> None:
    assert cleaned(sources, "2025.04.24.25326361")[:2] == [
        "Examining inequality in healthcare utilization during pandemic",
        "disruptions",
    ]


def test_the_elti_brochure_loses_its_garbled_lines_and_keeps_its_paragraphs(
    sources: list[RawSource],
) -> None:
    lines = cleaned(sources, "ELTI-EAPB_Brochure")
    text = " ".join(" ".join(lines).split())

    assert not any(re.search(r"[\x80-\x9f]", line) for line in lines)
    assert "Housing is an essential need for every citizen; it is a" in text
    assert "energy efficiency upgrades and revitalizing rural areas." in text


def test_no_link_that_is_not_a_web_link_is_left(sources: list[RawSource]) -> None:
    cleaner = LineRuleCleaner()
    for s in sources:
        left = cleaner.clean(s.text, url=s.url)
        assert not re.search(r"\]\((?!\s*<?https?://)", left, re.I), s.url


def test_the_real_excerpts_in_the_fixtures_are_lines_of_the_sample(
    sources: list[RawSource],
) -> None:
    by_url: dict[str, set[str]] = {}
    for s in sources:
        by_url.setdefault(s.url, set()).update(s.text.split("\n"))
    for name, case in json.loads(FILE.read_text(encoding="utf-8")).items():
        if case["origin"] == "excerpt":
            assert set(case["text"]) - {""} <= by_url[case["url"]], name
