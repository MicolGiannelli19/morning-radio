from collections.abc import Generator
from datetime import date

import pytest
from fastapi.testclient import TestClient

from app.api.deps import get_briefing_store, get_user_store
from app.main import app
from app.models import Briefing, Profile, User
from app.store import InMemoryBriefingStore, InMemoryUserStore

ALICE = User(
    id="alice",
    name="Alice",
    profile=Profile(position="Analyst", interests=["Health"], location="USA"),
)
BOB = User(
    id="bob",
    name="Bob",
    profile=Profile(position="Founder", interests=["AI"], location="London"),
)


def briefing(day: str, markdown: str) -> Briefing:
    return Briefing(
        id=day, date=date.fromisoformat(day), headline=markdown, markdown=markdown
    )


BRIEFINGS = {
    "alice": [
        briefing("2025-05-05", "# Alice older"),
        briefing("2025-05-06", "# Alice newest"),
    ],
    "bob": [briefing("2025-05-06", "# Bob newest")],
}


@pytest.fixture
def client() -> Generator[TestClient]:
    """A client wired to in-memory stores, so tests never read backend/data.

    Each store is built once per test and shared by every request, so a save
    made by one request is seen by the next, as with the real stores.
    """
    users = InMemoryUserStore([ALICE, BOB])
    briefings = InMemoryBriefingStore(BRIEFINGS)
    app.dependency_overrides[get_user_store] = lambda: users
    app.dependency_overrides[get_briefing_store] = lambda: briefings
    with TestClient(app) as c:
        yield c
    app.dependency_overrides.clear()


def as_user(user_id: str) -> dict[str, str]:
    return {"X-User-Id": user_id}
