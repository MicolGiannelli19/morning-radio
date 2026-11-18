import json
from datetime import date
from pathlib import Path

import pytest

from app.core.config import settings
from app.store import (
    FileBriefingStore,
    FileUserStore,
    InMemoryUserStore,
    headline_of,
)
from tests.conftest import ALICE


@pytest.fixture
def briefings_dir(tmp_path: Path) -> Path:
    alice = tmp_path / "alice"
    alice.mkdir()
    (alice / "2025-05-05.md").write_text("# Older\n\nbody", encoding="utf-8")
    (alice / "2025-05-06.md").write_text("intro\n# Newest\n\nbody", encoding="utf-8")
    (alice / "notes.md").write_text("# Not a briefing", encoding="utf-8")
    (tmp_path / "secret.md").write_text("# Outside", encoding="utf-8")
    return tmp_path


def test_headline_is_first_h1_or_fallback() -> None:
    assert headline_of("text\n## Sub\n# Title \n# Second", "x") == "Title"
    assert headline_of("no heading", "fallback") == "fallback"


def test_lists_dated_files_newest_first(briefings_dir: Path) -> None:
    summaries = FileBriefingStore(briefings_dir).list_briefings("alice")
    assert [(s.id, s.date, s.headline) for s in summaries] == [
        ("2025-05-06", date(2025, 5, 6), "Newest"),
        ("2025-05-05", date(2025, 5, 5), "Older"),
    ]


def test_user_without_folder_has_no_briefings(briefings_dir: Path) -> None:
    assert FileBriefingStore(briefings_dir).list_briefings("bob") == []


def test_reads_one_briefing(briefings_dir: Path) -> None:
    briefing = FileBriefingStore(briefings_dir).get_briefing("alice", "2025-05-05")
    assert briefing is not None
    assert briefing.markdown == "# Older\n\nbody"


@pytest.mark.parametrize(
    "briefing_id", ["2024-01-01", "notes", "../secret", "../../etc/passwd"]
)
def test_missing_or_unsafe_ids_return_none(
    briefings_dir: Path, briefing_id: str
) -> None:
    assert FileBriefingStore(briefings_dir).get_briefing("alice", briefing_id) is None


def test_file_user_store(tmp_path: Path) -> None:
    path = tmp_path / "users.json"
    profile = {"position": "Analyst", "interests": ["Health"], "location": "USA"}
    path.write_text(json.dumps([{"id": "alice", "name": "Alice", "profile": profile}]))
    store = FileUserStore(path)
    assert [u.id for u in store.list_users()] == ["alice"]
    user = store.get_user("alice")
    assert user is not None and user.profile.location == "USA"
    assert store.get_user("bob") is None


def test_shipped_seed_data_is_valid() -> None:
    """The demo data in backend/data loads, and every user has a briefing."""
    users = FileUserStore(settings.DATA_DIR / "users.json").list_users()
    briefings = FileBriefingStore(settings.DATA_DIR / "briefings")
    assert {u.id for u in users} == {"policy-analyst", "startup-founder"}
    for user in users:
        assert briefings.list_briefings(user.id), user.id


def test_file_user_store_updates_interests(tmp_path: Path) -> None:
    path = tmp_path / "users.json"
    profile = {"position": "Analyst", "interests": ["Health"], "location": "USA"}
    path.write_text(json.dumps([{"id": "alice", "name": "Alice", "profile": profile}]))
    store = FileUserStore(path)
    updated = store.update_interests("alice", ["Vaccines"])
    assert updated is not None and updated.profile.interests == ["Vaccines"]
    reread = FileUserStore(path).get_user("alice")
    assert reread is not None and reread.profile.interests == ["Vaccines"]
    assert store.update_interests("nobody", ["x"]) is None
    assert not path.with_suffix(".json.tmp").exists()


def test_in_memory_user_store_updates_interests() -> None:
    store = InMemoryUserStore([ALICE])
    updated = store.update_interests("alice", ["Vaccines"])
    assert updated is not None and updated.profile.interests == ["Vaccines"]
    assert ALICE.profile.interests == ["Health"]  # the original is not mutated
    assert store.update_interests("nobody", ["x"]) is None
