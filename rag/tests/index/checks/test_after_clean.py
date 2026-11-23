import pytest

from rag.index.checks import CheckServices
from rag.index.checks.after_clean import ExtractionFailed, ExtractionFailedSettings
from rag.models import CheckResult, Source


def check(min_letters: int = 20) -> ExtractionFailed:
    settings = ExtractionFailedSettings(enabled=True, min_letters=min_letters)
    return ExtractionFailed(settings, CheckServices())


def source(cleaned_text: str) -> Source:
    return Source(
        id="s1",
        url="https://example.com/a",
        title="T",
        description="",
        raw_text="Far more raw text than the check should ever look at.",
        cleaned_text=cleaned_text,
    )


def test_text_under_the_limit_is_a_failed_extraction_and_text_at_it_is_not() -> None:
    assert check().run(source("x" * 20)).verdict == "pass"
    assert check().run(source("x" * 19)) == CheckResult(
        "extraction_failed", "reject", "extraction_failed"
    )


@pytest.mark.parametrize(
    "text",
    [
        "",
        "# A long heading with nothing under it\n\n## And another one",
        "* * *\n\n| --- | --- | --- | --- | --- |\n\n" + "!" * 50,
        "[Read](https://example.com/a-very-long-address-that-is-not-text)",
    ],
    ids=["nothing", "headings", "no letters", "the address of a link"],
)
def test_what_is_not_body_text_does_not_count(text: str) -> None:
    assert check().run(source(text)).verdict == "reject"


def test_the_text_of_a_link_counts() -> None:
    assert check().run(source(f"[{'x' * 20}](https://x.com)")).verdict == "pass"


def test_a_chinese_or_japanese_character_counts_as_two() -> None:
    assert check().run(source("新" * 10)).verdict == "pass"
    assert check().run(source("新" * 9)).verdict == "reject"
