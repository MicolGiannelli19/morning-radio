"""Where users and briefings are read from.

Routes only see the `UserStore` and `BriefingStore` interfaces, so the
file-backed stores used by the walking skeleton can be swapped for the App DB
(Postgres) without touching the API. The in-memory stores are the offline
fakes used in tests.

File layout read by the file-backed stores:

    <data_dir>/users.json                          list of users with their profile
    <data_dir>/briefings/<user_id>/<YYYY-MM-DD>.md  one Markdown briefing per day
"""

import json
import re
from datetime import date
from pathlib import Path
from typing import Protocol

from app.models import Briefing, BriefingSummary, User

BRIEFING_ID = re.compile(r"\d{4}-\d{2}-\d{2}")


class UserStore(Protocol):
    def list_users(self) -> list[User]: ...

    def get_user(self, user_id: str) -> User | None: ...

    def update_interests(self, user_id: str, interests: list[str]) -> User | None:
        """Replace the user's interests; `None` if there is no such user."""
        ...


class BriefingStore(Protocol):
    def list_briefings(self, user_id: str) -> list[BriefingSummary]:
        """The user's briefings, newest first."""
        ...

    def get_briefing(self, user_id: str, briefing_id: str) -> Briefing | None: ...


def headline_of(markdown: str, fallback: str) -> str:
    """The first level-1 heading, or `fallback` if there is none."""
    for line in markdown.splitlines():
        if line.startswith("# "):
            return line[2:].strip()
    return fallback


class InMemoryUserStore:
    def __init__(self, users: list[User]) -> None:
        self._users = {user.id: user for user in users}

    def list_users(self) -> list[User]:
        return list(self._users.values())

    def get_user(self, user_id: str) -> User | None:
        return self._users.get(user_id)

    def update_interests(self, user_id: str, interests: list[str]) -> User | None:
        user = self._users.get(user_id)
        if user is None:
            return None
        profile = user.profile.model_copy(update={"interests": interests})
        self._users[user_id] = user.model_copy(update={"profile": profile})
        return self._users[user_id]


class InMemoryBriefingStore:
    def __init__(self, briefings: dict[str, list[Briefing]]) -> None:
        self._briefings = briefings

    def list_briefings(self, user_id: str) -> list[BriefingSummary]:
        briefings = sorted(
            self._briefings.get(user_id, []), key=lambda b: b.date, reverse=True
        )
        return [
            BriefingSummary(**b.model_dump(exclude={"markdown"})) for b in briefings
        ]

    def get_briefing(self, user_id: str, briefing_id: str) -> Briefing | None:
        return next(
            (b for b in self._briefings.get(user_id, []) if b.id == briefing_id), None
        )


class FileUserStore:
    def __init__(self, path: Path) -> None:
        self._path = path

    def list_users(self) -> list[User]:
        raw = json.loads(self._path.read_text(encoding="utf-8"))
        return [User.model_validate(item) for item in raw]

    def get_user(self, user_id: str) -> User | None:
        return next((u for u in self.list_users() if u.id == user_id), None)

    def update_interests(self, user_id: str, interests: list[str]) -> User | None:
        # Read-modify-write of one file: fine for the walking skeleton, not for
        # concurrent writers. The App DB store replaces this with a row update.
        users = self.list_users()
        user = next((u for u in users if u.id == user_id), None)
        if user is None:
            return None
        user.profile.interests = interests
        payload = json.dumps([u.model_dump() for u in users], indent=2) + "\n"
        tmp = self._path.with_suffix(".json.tmp")
        tmp.write_text(payload, encoding="utf-8")
        tmp.replace(self._path)  # atomic, so a crash never leaves half a file
        return user


class FileBriefingStore:
    def __init__(self, root: Path) -> None:
        self._root = root

    def list_briefings(self, user_id: str) -> list[BriefingSummary]:
        summaries = [
            BriefingSummary(**b.model_dump(exclude={"markdown"}))
            for b in (self._read(path) for path in self._paths(user_id))
        ]
        return sorted(summaries, key=lambda b: b.date, reverse=True)

    def get_briefing(self, user_id: str, briefing_id: str) -> Briefing | None:
        # Only ids that look like a date ever reach the filesystem, so a
        # crafted id can't escape the user's folder.
        if not BRIEFING_ID.fullmatch(briefing_id):
            return None
        path = self._root / user_id / f"{briefing_id}.md"
        return self._read(path) if path.is_file() else None

    def _paths(self, user_id: str) -> list[Path]:
        folder = self._root / user_id
        if not folder.is_dir():
            return []
        return [p for p in folder.glob("*.md") if BRIEFING_ID.fullmatch(p.stem)]

    @staticmethod
    def _read(path: Path) -> Briefing:
        markdown = path.read_text(encoding="utf-8")
        return Briefing(
            id=path.stem,
            date=date.fromisoformat(path.stem),
            headline=headline_of(markdown, fallback=path.stem),
            markdown=markdown,
        )
