import json
from collections.abc import Mapping
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

import pytest

from eval.fetch_sources import (
    USER_AGENT,
    RateLimited,
    fetch_source,
    main,
    source_titles,
    strip_trailing_sections,
    with_retries,
)
from rag.index.loaders import JsonFileLoader

NOW = datetime(2026, 12, 5, 9, 0, tzinfo=UTC)

ARTICLE_TEXT = """Wojtek was a bear.

== Life ==
He carried shells.

=== Notes on diet ===
He liked beer.

== See also ==
Bears in war

== References ==
1. A book."""


class FakeWikipedia:
    """Answers like the MediaWiki query API, from a dict of title to text."""

    def __init__(
        self, articles: Mapping[str, str], disambiguations: frozenset[str] = frozenset()
    ) -> None:
        self.articles = dict(articles)
        self.disambiguations = disambiguations
        self.asked: list[str] = []

    def __call__(self, params: Mapping[str, str]) -> Any:
        title = params["titles"]
        self.asked.append(title)
        if title not in self.articles:
            return {"query": {"pages": [{"title": title, "missing": True}]}}
        url = "https://en.wikipedia.org/wiki/" + title.replace(" ", "_")
        page: dict[str, Any] = {
            "title": title,
            "fullurl": url,
            "extract": self.articles[title],
            "revisions": [{"revid": 1234}],
        }
        if title in self.disambiguations:
            page["pageprops"] = {"disambiguation": ""}
        return {"query": {"pages": [page]}}


def write_candidates(path: Path, cases: Mapping[str, list[str]]) -> None:
    path.write_text(
        json.dumps(
            {
                case_id: [
                    {"title": t, "url": "u", "grade": 2, "hard_negative": False}
                    for t in titles
                ]
                for case_id, titles in cases.items()
            }
        )
    )


def test_each_article_is_listed_once_even_when_cases_share_it() -> None:
    candidates = {
        "a": [{"title": "Jazz"}, {"title": "Bebop"}],
        "b": [{"title": "Jazz"}, {"title": "Blues"}],
    }

    assert source_titles(candidates) == ["Jazz", "Bebop", "Blues"]


def test_the_trailing_clutter_sections_are_dropped() -> None:
    text = strip_trailing_sections(ARTICLE_TEXT)

    assert "Bears in war" not in text
    assert "A book" not in text


def test_the_body_keeps_its_headings_as_plain_lines() -> None:
    text = strip_trailing_sections(ARTICLE_TEXT)

    assert text == (
        "Wojtek was a bear.\n\nLife\nHe carried shells.\n\nNotes on diet\nHe liked beer."
    )


def test_an_article_is_fetched_with_its_revision_and_url() -> None:
    article = fetch_source("Wojtek", FakeWikipedia({"Wojtek": ARTICLE_TEXT}))

    assert article is not None
    assert article.revision_id == 1234
    assert article.url == "https://en.wikipedia.org/wiki/Wojtek"
    assert article.text.startswith("Wojtek was a bear.")
    assert "A book" not in article.text


def test_a_missing_article_is_none() -> None:
    assert fetch_source("Nope", FakeWikipedia({})) is None


def test_a_disambiguation_page_is_marked() -> None:
    wikipedia = FakeWikipedia(
        {"Mercury": "Mercury may refer to:\n\nMercury (planet)"},
        disambiguations=frozenset({"Mercury"}),
    )

    article = fetch_source("Mercury", wikipedia)

    assert article is not None
    assert article.disambiguation


def test_an_article_is_not_marked_as_a_disambiguation_page() -> None:
    article = fetch_source("Wojtek", FakeWikipedia({"Wojtek": ARTICLE_TEXT}))

    assert article is not None
    assert not article.disambiguation


def test_a_disambiguation_page_is_reported_not_saved_and_fails_the_run(
    tmp_path: Path, capsys: Any
) -> None:
    candidates, out = tmp_path / "candidates.json", tmp_path / "sources.json"
    write_candidates(candidates, {"bears": ["Wojtek", "Mercury"]})
    wikipedia = FakeWikipedia(
        {"Wojtek": ARTICLE_TEXT, "Mercury": "Mercury may refer to:"},
        disambiguations=frozenset({"Mercury"}),
    )

    code = main(candidates, out, get_json=wikipedia, now=NOW)

    assert code == 1
    assert "Disambiguation page: Mercury" in capsys.readouterr().err
    assert list(json.loads(out.read_text())["reference_by_id"]) == ["wikipedia:Wojtek"]


def test_the_user_agent_names_no_person() -> None:
    assert "@" not in USER_AGENT


def test_the_run_writes_sources_the_json_loader_reads(tmp_path: Path) -> None:
    candidates, out = tmp_path / "candidates.json", tmp_path / "sources.json"
    write_candidates(candidates, {"bears": ["Wojtek"], "war": ["Wojtek"]})
    wikipedia = FakeWikipedia({"Wojtek": ARTICLE_TEXT})

    assert main(candidates, out, get_json=wikipedia, now=NOW) == 0

    assert wikipedia.asked == ["Wojtek"]
    [source] = list(JsonFileLoader(out).load())
    assert source.ref_id == "wikipedia:Wojtek"
    assert source.url == "https://en.wikipedia.org/wiki/Wojtek"
    assert source.source_type == "wikipedia"
    assert source.text.startswith("Wojtek was a bear.")


def test_each_source_keeps_its_revision_and_licence(tmp_path: Path) -> None:
    candidates, out = tmp_path / "candidates.json", tmp_path / "sources.json"
    write_candidates(candidates, {"bears": ["Wojtek"]})

    main(candidates, out, get_json=FakeWikipedia({"Wojtek": ARTICLE_TEXT}), now=NOW)

    source = json.loads(out.read_text())["reference_by_id"]["wikipedia:Wojtek"]
    assert source["revision_id"] == 1234
    assert source["licence"] == "CC BY-SA 4.0"
    assert "Wojtek" in source["attribution"]
    assert source["fetched_at"] == "2026-12-05T09:00:00+00:00"


def test_a_missing_article_is_reported_and_fails_the_run(
    tmp_path: Path, capsys: Any
) -> None:
    candidates, out = tmp_path / "candidates.json", tmp_path / "sources.json"
    write_candidates(candidates, {"bears": ["Wojtek", "Nope"]})

    code = main(
        candidates, out, get_json=FakeWikipedia({"Wojtek": ARTICLE_TEXT}), now=NOW
    )

    assert code == 1
    assert "Nope" in capsys.readouterr().err
    assert list(json.loads(out.read_text())["reference_by_id"]) == ["wikipedia:Wojtek"]


class Sleeps:
    def __init__(self) -> None:
        self.seconds: list[float] = []

    def __call__(self, seconds: float) -> None:
        self.seconds.append(seconds)


def test_a_rate_limited_request_waits_as_asked_then_tries_again() -> None:
    answers: list[Any] = [RateLimited(retry_after=2.0), {"ok": True}]

    def flaky(params: Mapping[str, str]) -> Any:  # noqa: ARG001
        answer = answers.pop(0)
        if isinstance(answer, Exception):
            raise answer
        return answer

    sleeps = Sleeps()

    assert with_retries(flaky, sleep=sleeps)({}) == {"ok": True}
    assert sleeps.seconds == [2.0]


def test_a_request_still_rate_limited_after_every_try_gives_up() -> None:
    def always_limited(params: Mapping[str, str]) -> Any:  # noqa: ARG001
        raise RateLimited(retry_after=1.0)

    sleeps = Sleeps()

    with pytest.raises(RateLimited):
        with_retries(always_limited, sleep=sleeps, tries=3)({})
    assert sleeps.seconds == [1.0, 1.0]


def test_the_run_pauses_between_articles(tmp_path: Path) -> None:
    candidates, out = tmp_path / "candidates.json", tmp_path / "sources.json"
    write_candidates(candidates, {"bears": ["Wojtek", "Bear"]})
    wikipedia = FakeWikipedia({"Wojtek": ARTICLE_TEXT, "Bear": "A bear."})
    sleeps = Sleeps()

    main(candidates, out, get_json=wikipedia, now=NOW, sleep=sleeps, pause=1.5)

    assert sleeps.seconds == [1.5, 1.5]


def test_an_article_that_fails_is_reported_and_the_run_goes_on(
    tmp_path: Path, capsys: Any
) -> None:
    candidates, out = tmp_path / "candidates.json", tmp_path / "sources.json"
    write_candidates(candidates, {"bears": ["Broken", "Wojtek"]})
    wikipedia = FakeWikipedia({"Wojtek": ARTICLE_TEXT})

    def flaky(params: Mapping[str, str]) -> Any:
        if params["titles"] == "Broken":
            raise RateLimited(retry_after=1.0)
        return wikipedia(params)

    assert main(candidates, out, get_json=flaky, now=NOW) == 1

    assert "Failed: Broken" in capsys.readouterr().err
    assert list(json.loads(out.read_text())["reference_by_id"]) == ["wikipedia:Wojtek"]


def test_a_rerun_keeps_what_it_has_and_fetches_only_the_rest(tmp_path: Path) -> None:
    candidates, out = tmp_path / "candidates.json", tmp_path / "sources.json"
    write_candidates(candidates, {"bears": ["Wojtek", "Bear"]})
    main(candidates, out, get_json=FakeWikipedia({"Wojtek": ARTICLE_TEXT}), now=NOW)
    wikipedia = FakeWikipedia({"Wojtek": ARTICLE_TEXT, "Bear": "A bear."})

    assert main(candidates, out, get_json=wikipedia, now=NOW) == 0

    assert wikipedia.asked == ["Bear"]
    assert sorted(json.loads(out.read_text())["reference_by_id"]) == [
        "wikipedia:Bear",
        "wikipedia:Wojtek",
    ]


def test_progress_is_saved_as_it_goes(tmp_path: Path) -> None:
    candidates, out = tmp_path / "candidates.json", tmp_path / "sources.json"
    write_candidates(candidates, {"bears": ["Wojtek", "Bear"]})
    wikipedia = FakeWikipedia({"Wojtek": ARTICLE_TEXT})

    def interrupted(params: Mapping[str, str]) -> Any:
        if params["titles"] == "Bear":
            raise KeyboardInterrupt
        return wikipedia(params)

    with pytest.raises(KeyboardInterrupt):
        main(candidates, out, get_json=interrupted, now=NOW, save_every=1)

    assert list(json.loads(out.read_text())["reference_by_id"]) == ["wikipedia:Wojtek"]
