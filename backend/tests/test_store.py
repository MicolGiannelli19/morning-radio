"""Store tests.

The contract tests run against every implementation of `UserStore` and
`BriefingStore`. A new implementation (the App DB) is added to the fixture
params and must pass the same tests, which is what makes it a safe swap.
Behaviour only one implementation has is tested at the end.
"""

import json
from collections.abc import Callable
from datetime import date
from pathlib import Path

import pytest

from app.core.config import settings
from app.models import Briefing, BriefingSummary, Profile, User
from app.store import (
    BriefingStore,
    FileBriefingStore,
    FileUserStore,
    InMemoryBriefingStore,
    InMemoryUserStore,
    UserStore,
    headline_of,
)
from tests.conftest import ALICE, BOB

NEW_PROFILE = Profile(position="Editor", interests=["Vaccines"], location="Canada")

# Briefing Markdown per user and day; the headline is the first `# ` heading.
BRIEFING_TEXT = {
    "alice": {
        "2025-05-05": "# Older\n\nbody",
        "2025-05-06": "intro\n# Newest\n\nbody",
    },
    "bob": {"2025-05-04": "# Bob's\n\nbody"},
}


def file_user_store(tmp_path: Path, users: list[User]) -> UserStore:
    path = tmp_path / "users.json"
    path.write_text(json.dumps([u.model_dump() for u in users]), encoding="utf-8")
    return FileUserStore(path)


def memory_user_store(_: Path, users: list[User]) -> UserStore:
    return InMemoryUserStore(users)


def write_briefing_files(root: Path, text: dict[str, dict[str, str]]) -> None:
    for user_id, days in text.items():
        (root / user_id).mkdir(parents=True)
        for day, markdown in days.items():
            (root / user_id / f"{day}.md").write_text(markdown, encoding="utf-8")


def file_briefing_store(
    tmp_path: Path, text: dict[str, dict[str, str]]
) -> BriefingStore:
    write_briefing_files(tmp_path, text)
    return FileBriefingStore(tmp_path)


def memory_briefing_store(_: Path, text: dict[str, dict[str, str]]) -> BriefingStore:
    return InMemoryBriefingStore(
        {
            user_id: [
                Briefing(
                    id=day,
                    date=date.fromisoformat(day),
                    headline=headline_of(markdown, fallback=day),
                    markdown=markdown,
                )
                for day, markdown in days.items()
            ]
            for user_id, days in text.items()
        }
    )


UserStoreFactory = Callable[[Path, list[User]], UserStore]
BriefingStoreFactory = Callable[[Path, dict[str, dict[str, str]]], BriefingStore]


@pytest.fixture(params=[memory_user_store, file_user_store], ids=["memory", "file"])
def user_store(request: pytest.FixtureRequest, tmp_path: Path) -> UserStore:
    factory: UserStoreFactory = request.param
    return factory(tmp_path, [ALICE, BOB])


@pytest.fixture(
    params=[memory_briefing_store, file_briefing_store], ids=["memory", "file"]
)
def briefing_store(request: pytest.FixtureRequest, tmp_path: Path) -> BriefingStore:
    factory: BriefingStoreFactory = request.param
    return factory(tmp_path, BRIEFING_TEXT)


# --- UserStore contract ------------------------------------------------------


def test_lists_every_user(user_store: UserStore) -> None:
    assert user_store.list_users() == [ALICE, BOB]


def test_gets_a_user_by_id(user_store: UserStore) -> None:
    assert user_store.get_user("alice") == ALICE
    assert user_store.get_user("mallory") is None


def test_update_profile_saves_and_returns_the_user(user_store: UserStore) -> None:
    updated = user_store.update_profile("alice", NEW_PROFILE)
    assert updated == ALICE.model_copy(update={"profile": NEW_PROFILE})
    assert user_store.get_user("alice") == updated
    assert user_store.get_user("bob") == BOB


def test_update_profile_of_unknown_user_is_none(user_store: UserStore) -> None:
    assert user_store.update_profile("mallory", NEW_PROFILE) is None


def test_update_does_not_change_users_returned_earlier(user_store: UserStore) -> None:
    before = user_store.get_user("alice")
    user_store.update_profile("alice", NEW_PROFILE)
    assert before == ALICE
    assert ALICE.profile.location == "USA"


# --- BriefingStore contract --------------------------------------------------


def test_lists_summaries_newest_first(briefing_store: BriefingStore) -> None:
    summaries = briefing_store.list_briefings("alice")
    assert summaries == [
        BriefingSummary(id="2025-05-06", date=date(2025, 5, 6), headline="Newest"),
        BriefingSummary(id="2025-05-05", date=date(2025, 5, 5), headline="Older"),
    ]
    assert all(type(s) is BriefingSummary for s in summaries)  # no Markdown


def test_user_without_briefings_has_an_empty_list(
    briefing_store: BriefingStore,
) -> None:
    assert briefing_store.list_briefings("carol") == []


def test_gets_one_briefing_with_its_markdown(briefing_store: BriefingStore) -> None:
    briefing = briefing_store.get_briefing("alice", "2025-05-05")
    assert briefing is not None
    assert briefing.headline == "Older"
    assert briefing.markdown == "# Older\n\nbody"


@pytest.mark.parametrize(
    ("user_id", "briefing_id"),
    [
        ("alice", "2024-01-01"),  # no such briefing
        ("bob", "2025-05-05"),  # Alice's briefing, asked for by Bob
        ("carol", "2025-05-05"),  # a user with no briefings
    ],
)
def test_missing_or_other_users_briefing_is_none(
    briefing_store: BriefingStore, user_id: str, briefing_id: str
) -> None:
    assert briefing_store.get_briefing(user_id, briefing_id) is None


# --- File stores only --------------------------------------------------------


def test_headline_is_first_h1_or_fallback() -> None:
    assert headline_of("text\n## Sub\n# Title \n# Second", "x") == "Title"
    assert headline_of("no heading", "fallback") == "fallback"


def test_file_store_ignores_files_not_named_like_a_date(tmp_path: Path) -> None:
    write_briefing_files(tmp_path, BRIEFING_TEXT)
    (tmp_path / "alice" / "notes.md").write_text("# Not a briefing", encoding="utf-8")
    ids = [s.id for s in FileBriefingStore(tmp_path).list_briefings("alice")]
    assert ids == ["2025-05-06", "2025-05-05"]


def test_file_store_ignores_files_named_like_an_impossible_date(
    tmp_path: Path,
) -> None:
    write_briefing_files(tmp_path, BRIEFING_TEXT)
    (tmp_path / "alice" / "2025-13-45.md").write_text("# Bad", encoding="utf-8")
    store = FileBriefingStore(tmp_path)
    ids = [s.id for s in store.list_briefings("alice")]
    assert ids == ["2025-05-06", "2025-05-05"]
    assert store.get_briefing("alice", "2025-13-45") is None


@pytest.mark.parametrize("briefing_id", ["notes", "../secret", "../../etc/passwd"])
def test_file_store_never_opens_unsafe_ids(tmp_path: Path, briefing_id: str) -> None:
    write_briefing_files(tmp_path, BRIEFING_TEXT)
    (tmp_path / "alice" / "notes.md").write_text("# Notes", encoding="utf-8")
    (tmp_path / "secret.md").write_text("# Outside", encoding="utf-8")
    assert FileBriefingStore(tmp_path).get_briefing("alice", briefing_id) is None


def test_file_user_store_writes_atomically(tmp_path: Path) -> None:
    store = file_user_store(tmp_path, [ALICE])
    store.update_profile("alice", NEW_PROFILE)
    reread = FileUserStore(tmp_path / "users.json").get_user("alice")
    assert reread is not None and reread.profile == NEW_PROFILE
    assert [p.name for p in tmp_path.iterdir()] == ["users.json"]  # no temp left


def test_file_user_store_cleans_up_when_the_rename_fails(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    store = file_user_store(tmp_path, [ALICE])

    def fail(_self: Path, _target: Path) -> Path:
        raise OSError("disk full")

    monkeypatch.setattr(Path, "replace", fail)
    with pytest.raises(OSError, match="disk full"):
        store.update_profile("alice", NEW_PROFILE)
    assert [p.name for p in tmp_path.iterdir()] == ["users.json"]
    assert store.get_user("alice") == ALICE  # the old file is untouched


def test_what_brief_generate_writes_can_be_read() -> None:
    """The App DB contract: `rag` tests that it writes this example (ADR 0006)."""
    example = Path(__file__).parents[2] / "fixtures" / "app-db"
    [user] = FileUserStore(example / "users.json").list_users()
    assert user.profile.interests == ["Telemedicine", "Drug pricing"]

    store = FileBriefingStore(example / "briefings")
    [summary] = store.list_briefings(user.id)
    assert summary.headline == "Morning briefing, 6 May 2025"
    briefing = store.get_briefing(user.id, "2025-05-06")
    assert briefing is not None
    assert "## Sources" in briefing.markdown


def test_shipped_seed_data_is_valid() -> None:
    """The demo data in backend/data loads, and every user has a briefing."""
    users = FileUserStore(settings.DATA_DIR / "users.json").list_users()
    briefings = FileBriefingStore(settings.DATA_DIR / "briefings")
    assert {u.id for u in users} == {
        "policy-analyst",
        "startup-founder",
        "football-scout",
        "data-scientist",
    }
    for user in users:
        assert briefings.list_briefings(user.id), user.id
