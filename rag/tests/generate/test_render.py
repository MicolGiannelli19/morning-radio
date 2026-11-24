"""The Markdown a draft becomes. What the writer wrote is never trusted (G4, G6)."""

from dataclasses import replace
from datetime import date
from pathlib import Path

import pytest

from rag.generate.models import (
    Citation,
    Draft,
    DraftItem,
    DraftSection,
    RetrievedSource,
)
from rag.generate.render import MarkdownRenderer
from tests.generate.made_up import AS_OF, PROFILE, id_of, retrieved

TELEMEDICINE, PRICING = PROFILE.interests
EXAMPLE = Path(__file__).parents[3] / "fixtures/app-db/briefings/example-user"
A, B = retrieved("a"), retrieved("b")
render = MarkdownRenderer().render


def section(interest: str, *items: DraftItem) -> DraftSection:
    return DraftSection(interest=interest, items=items)


def item(text: str, *cites: int, why: str = "") -> DraftItem:
    return DraftItem(text=text, why_it_matters=why, cites=cites)


def rendered(
    *sections: DraftSection, sources: tuple[RetrievedSource, ...] = (A, B)
) -> str:
    markdown, _ = render(Draft(sections), sources, profile=PROFILE, as_of=AS_OF)
    return markdown


def test_a_briefing_is_written_as_in_the_example_the_app_reads() -> None:
    visits = replace(
        retrieved("visits", url="https://www.example.com/visits", title="Video visits"),
        published_at=date(2025, 5, 5),
    )
    licence = replace(
        retrieved("licence", url="https://example.org/licence", title="One licence"),
        published_at=date(2025, 4, 30),
    )
    draft = section(
        TELEMEDICINE,
        item(
            "Visits by video are paid for until September.",
            2,
            why="it sets your budget.",
        ),
        item("Two states agree on one licence.", 1, 2),
    )

    example = (EXAMPLE / "2025-05-06.md").read_text(encoding="utf-8")
    assert rendered(draft, sources=(licence, visits)) == example


def test_the_citations_say_what_each_number_in_the_markdown_is() -> None:
    _, citations = render(
        Draft((section(TELEMEDICINE, item("One.", 2), item("Two.", 2)),)),
        (A, B),
        profile=PROFILE,
        as_of=AS_OF,
    )

    assert citations == (
        Citation(
            number=1,
            source_id=id_of("b"),
            url="https://example.com/b",
            title="Title b",
            published_at=AS_OF,
        ),
    )


@pytest.mark.parametrize("cites", [(3,), (0,), (-1,), (1, 3), ()])
def test_an_item_citing_an_unknown_source_or_none_is_never_rendered(
    cites: tuple[int, ...],
) -> None:
    markdown, citations = render(
        Draft((section(TELEMEDICINE, item("Made up.", *cites)),)),
        (A, B),
        profile=PROFILE,
        as_of=AS_OF,
    )

    assert "Made up" not in markdown
    assert citations == ()
    assert "## Sources" not in markdown


def test_an_item_for_an_interest_the_user_does_not_have_is_never_rendered() -> None:
    assert "Other" not in rendered(section("Something else", item("Other.", 1)))


def test_an_item_with_no_text_is_never_rendered() -> None:
    assert "## Sources" not in rendered(section(TELEMEDICINE, item("https://x.y", 1)))


def test_interests_with_no_items_are_said_to_have_no_news() -> None:
    assert f"*No news for: {TELEMEDICINE}, {PRICING}.*" in rendered()
    assert f"*No news for: {PRICING}.*" in rendered(
        section(TELEMEDICINE, item("News.", 1))
    )


def test_sections_are_in_the_order_of_the_profile() -> None:
    markdown = rendered(
        section(PRICING, item("Second.", 1)), section(TELEMEDICINE, item("First.", 2))
    )
    assert markdown.index("First.") < markdown.index("Second.")


@pytest.mark.parametrize(
    "made_up",
    [
        "https://evil.example/x",
        "HTTP://evil.example",
        "www.evil.example",
        "www. evil.example",
        "someone@evil.example",
        "mailto:someone@evil.example",
        "[click](https://evil.example)",
        "[click](//evil.example)",
        "[click][1]",
        "<https://evil.example>",
        "![x](https://evil.example/pixel)",
        "https&colon;&sol;&sol;evil.example",
        "&#104;ttps://evil.example",
        "www&period;evil.example",
        "[click]: //evil.example",
        "a [[1]](//evil.example)",
    ],
)
def test_a_link_the_writer_made_up_never_becomes_one(made_up: str) -> None:
    markdown = rendered(
        section(TELEMEDICINE, item(f"News {made_up} today.", 1, why=f"See {made_up} ."))
    )
    text = markdown.replace("https://example.com/a", "").replace("[[1]]()", "")
    news = text.partition("## Sources")[0]

    # Nothing is left that is one, or that Markdown or an entity can turn into one.
    for one in ("https://", "www.", "@"):
        assert one not in news.lower()
    unescaped = news.replace("\\\\", "")
    for character in "[]<&":
        assert unescaped.count(character) == unescaped.count(f"\\{character}")


def test_text_can_not_start_a_line_or_a_heading_of_its_own() -> None:
    markdown = rendered(section(TELEMEDICINE, item("One.\n\n## Sources\n\n- two", 1)))
    assert "- One. \\#\\# Sources - two [[1]]" in markdown


def test_a_source_can_not_break_out_of_its_link() -> None:
    hostile = retrieved(
        "h", url="https://example.com/a_(b)<c>d", title="T](https://evil.example) [x"
    )
    markdown = rendered(section(TELEMEDICINE, item("News.", 1)), sources=(hostile,))

    assert "(https://example.com/a_%28b%29%3Cc%3Ed)" in markdown
    assert "evil.example" not in markdown


def test_a_source_with_no_title_is_named_after_its_site() -> None:
    untitled = retrieved("u", url="https://www.example.com/u", title="")
    markdown = rendered(section(TELEMEDICINE, item("News.", 1)), sources=(untitled,))
    assert "1. [example.com](https://www.example.com/u), example.com, 6 May" in markdown
