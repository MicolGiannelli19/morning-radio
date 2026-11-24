"""The App DB, as `brief` sees it: it reads profiles and writes briefings (ADR 0006).

While the App DB is files, the format is the one `backend` owns (ADR 0005). An
example both projects test against is in `fixtures/app-db/`.
"""

import json
import tempfile
from collections.abc import Iterator
from dataclasses import dataclass
from datetime import date
from pathlib import Path

from rag.generate.models import Profile


@dataclass(frozen=True, slots=True)
class User:
    id: str
    profile: Profile


class FileAppDb:
    def __init__(self, root: Path) -> None:
        self._root = root

    def users(self) -> Iterator[User]:
        """Every user. The file is read whole, so it is for the demo only (ADR 0005)."""
        raw = json.loads((self._root / "users.json").read_text(encoding="utf-8"))
        for user in raw:
            profile = user["profile"]
            yield User(
                id=user["id"],
                profile=Profile(
                    position=profile["position"],
                    interests=tuple(profile["interests"]),
                    location=profile["location"],
                ),
            )

    def user(self, user_id: str) -> User | None:
        return next((user for user in self.users() if user.id == user_id), None)

    def save_briefing(self, user_id: str, as_of: date, markdown: str) -> Path:
        """Save the user's briefing for the day, replacing any already there."""
        folder = self._root / "briefings" / user_id
        folder.mkdir(parents=True, exist_ok=True)
        path = folder / f"{as_of.isoformat()}.md"
        with tempfile.NamedTemporaryFile(
            "w", encoding="utf-8", dir=folder, suffix=".tmp", delete=False
        ) as tmp:
            tmp.write(markdown)
        try:
            # Atomic, so the app never reads half a briefing.
            Path(tmp.name).replace(path)
        except BaseException:
            Path(tmp.name).unlink(missing_ok=True)
            raise
        return path
