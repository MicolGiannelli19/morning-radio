"""The App DB contract (ADR 0006). `backend/tests/test_store.py` reads the same example."""

import shutil
from datetime import date
from pathlib import Path

import pytest

from brief.app_db import FileAppDb, User
from rag.generate.models import Profile

EXAMPLE = Path(__file__).parents[3] / "fixtures" / "app-db"
AS_OF = date(2025, 5, 6)
EXAMPLE_USER = User(
    id="example-user",
    profile=Profile(
        position="Analyst", interests=("Telemedicine", "Drug pricing"), location="USA"
    ),
)


@pytest.fixture
def app_db(tmp_path: Path) -> FileAppDb:
    shutil.copy(EXAMPLE / "users.json", tmp_path)
    return FileAppDb(tmp_path)


def test_the_users_and_profiles_of_the_example_are_read() -> None:
    assert list(FileAppDb(EXAMPLE).users()) == [EXAMPLE_USER]


def test_one_user_is_found_by_id() -> None:
    assert FileAppDb(EXAMPLE).user("example-user") == EXAMPLE_USER
    assert FileAppDb(EXAMPLE).user("nobody") is None


def test_a_briefing_is_saved_where_the_example_has_it(
    app_db: FileAppDb, tmp_path: Path
) -> None:
    example = EXAMPLE / "briefings" / "example-user" / "2025-05-06.md"
    markdown = example.read_text(encoding="utf-8")

    saved = app_db.save_briefing("example-user", AS_OF, markdown)

    assert saved.relative_to(tmp_path) == example.relative_to(EXAMPLE)
    assert saved.read_bytes() == example.read_bytes()


def test_a_second_briefing_for_the_day_replaces_the_first(app_db: FileAppDb) -> None:
    app_db.save_briefing("example-user", AS_OF, "# First\n")
    saved = app_db.save_briefing("example-user", AS_OF, "# Second\n")

    assert saved.read_text(encoding="utf-8") == "# Second\n"
    assert list(saved.parent.iterdir()) == [saved]


def test_a_briefing_that_cannot_be_saved_leaves_the_old_one(
    app_db: FileAppDb, monkeypatch: pytest.MonkeyPatch
) -> None:
    saved = app_db.save_briefing("example-user", AS_OF, "# First\n")

    def fail(_self: Path, _target: Path) -> Path:
        raise OSError("disk full")

    monkeypatch.setattr(Path, "replace", fail)
    with pytest.raises(OSError, match="disk full"):
        app_db.save_briefing("example-user", AS_OF, "# Second\n")

    assert saved.read_text(encoding="utf-8") == "# First\n"
    assert list(saved.parent.iterdir()) == [saved]
