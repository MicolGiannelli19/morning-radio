from collections import Counter
from datetime import date
from pathlib import Path
from typing import Any

import pytest

from eval.interests import (
    EXAMPLES_DIR,
    INTERESTS_PATH,
    Kind,
    load_interests,
    parse_interest_case,
)


def raw_case(**changes: Any) -> dict[str, Any]:
    case: dict[str, Any] = {
        "id": "football-london",
        "kind": "ambiguous",
        "split": "dev",
        "profile": {
            "location": "London, UK",
            "interests": ["football"],
            "format": "radio_script",
            "freshness": "timeless",
        },
        "meanings": {
            "football": {"means": "Association football", "not": ["American football"]}
        },
        "tests": "The right meaning is picked.",
    }
    return case | changes


# The interest list


def test_every_kind_has_at_least_three_cases() -> None:
    kinds = Counter(case.kind for case in load_interests(INTERESTS_PATH))

    assert {kind: kinds[kind] for kind in Kind if kinds[kind] < 3} == {}


def test_every_kind_is_split_mostly_dev_with_some_test() -> None:
    cases = load_interests(INTERESTS_PATH)

    for kind in Kind:
        splits = Counter(case.split for case in cases if case.kind == kind)
        assert splits["test"] >= 1, kind
        assert splits["dev"] > splits["test"], kind


def test_case_ids_are_unique() -> None:
    ids = [case.id for case in load_interests(INTERESTS_PATH)]

    assert len(ids) == len(set(ids))


def test_the_same_interest_in_other_words_points_to_a_case_in_the_same_split() -> None:
    cases = {case.id: case for case in load_interests(INTERESTS_PATH)}

    for case in cases.values():
        if case.same_as is not None:
            assert case.same_as in cases, case.id
            # Split by interest: one interest in two words must not leak across.
            assert cases[case.same_as].split == case.split, case.id


def test_the_interest_list_has_no_labels_yet() -> None:
    assert all(case.sources == () for case in load_interests(INTERESTS_PATH))


# The example of a labelled set


def test_the_example_labelled_set_reads_with_its_graded_sources() -> None:
    cases = load_interests(EXAMPLES_DIR / "retrieval.json")
    football = next(case for case in cases if case.id == "football-london")

    assert {label.grade for label in football.sources} == {0, 1, 2}
    assert any(label.hard_negative for label in football.sources)


# Reading one case


def test_a_case_is_read_with_its_profile_and_meanings() -> None:
    case = parse_interest_case(raw_case())

    assert case.kind is Kind.AMBIGUOUS
    assert case.profile.interests == ("football",)
    assert case.meanings["football"].means == "Association football"
    assert case.meanings["football"].not_ == ("American football",)
    assert case.as_of is None
    assert not case.expect_nothing


def test_a_profile_is_read_without_a_job() -> None:
    assert parse_interest_case(raw_case()).profile.position is None


def test_a_profile_is_read_with_a_job_when_it_has_one() -> None:
    profile = raw_case()["profile"] | {"position": "teacher"}

    assert parse_interest_case(raw_case(profile=profile)).profile.position == "teacher"


def test_no_eval_profile_relies_on_a_job() -> None:
    # A show is a small podcast for anyone: the eval profiles leave the job out.
    assert all(c.profile.position is None for c in load_interests(INTERESTS_PATH))


def test_a_recent_case_is_read_with_its_as_of_date() -> None:
    profile = raw_case()["profile"] | {"freshness": "recent"}

    case = parse_interest_case(raw_case(profile=profile, as_of="2026-12-04"))

    assert case.as_of == date(2026, 12, 4)


def test_a_recent_case_without_an_as_of_date_is_refused() -> None:
    profile = raw_case()["profile"] | {"freshness": "recent"}

    with pytest.raises(ValueError, match="as-of date"):
        parse_interest_case(raw_case(profile=profile))


def test_a_case_with_an_interest_but_no_intended_meaning_is_refused() -> None:
    with pytest.raises(ValueError, match="intended meaning"):
        parse_interest_case(raw_case(meanings={}))


def test_a_grade_outside_0_to_2_is_refused() -> None:
    sources = [{"source_id": "s1", "grade": 3, "hard_negative": False}]

    with pytest.raises(ValueError, match="grade"):
        parse_interest_case(raw_case(sources=sources))


def test_an_unknown_format_is_refused() -> None:
    profile = raw_case()["profile"] | {"format": "podcast"}

    with pytest.raises(ValueError, match="format"):
        parse_interest_case(raw_case(profile=profile))


def test_an_unknown_kind_is_refused() -> None:
    with pytest.raises(ValueError):
        parse_interest_case(raw_case(kind="spicy"))


def test_a_missing_file_is_reported(tmp_path: Path) -> None:
    with pytest.raises(FileNotFoundError):
        load_interests(tmp_path / "nope.json")
