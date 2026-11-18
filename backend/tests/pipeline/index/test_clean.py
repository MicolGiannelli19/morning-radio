from pipeline.index.clean import Cleaner, PassThroughCleaner, content_hash


def test_pass_through_cleaner_keeps_the_text_as_it_is() -> None:
    cleaner: Cleaner = PassThroughCleaner()
    text = "[iframe](javascript:false)\n\nThe article body."
    assert cleaner.clean(text) == text


def test_cleaner_names_its_version_for_the_record() -> None:
    assert PassThroughCleaner().version == "passthrough-0"


def test_the_same_cleaned_text_always_has_the_same_hash() -> None:
    assert content_hash("The article body.") == content_hash("The article body.")


def test_a_changed_text_has_a_different_hash() -> None:
    assert content_hash("The article body.") != content_hash("The article body!")
