import pytest
from fastapi.testclient import TestClient

from app.api.deps import get_briefing_store, get_user_store
from app.main import app
from app.models import MAX_INTERESTS, Profile, User
from app.store import InMemoryBriefingStore, InMemoryUserStore
from tests.conftest import ALICE, BOB, as_user

PROFILE = "/api/v1/me/profile"

ME_ROUTES = [
    "/api/v1/me",
    "/api/v1/me/briefings",
    "/api/v1/me/briefings/latest",
    "/api/v1/me/briefings/2025-05-06",
]


@pytest.mark.parametrize("path", ME_ROUTES)
def test_requires_a_user(client: TestClient, path: str) -> None:
    assert client.get(path).status_code == 401


@pytest.mark.parametrize("path", ME_ROUTES)
def test_rejects_an_unknown_user(client: TestClient, path: str) -> None:
    assert client.get(path, headers=as_user("mallory")).status_code == 401


def test_read_me_returns_profile(client: TestClient) -> None:
    response = client.get("/api/v1/me", headers=as_user("alice"))
    assert response.status_code == 200
    assert response.json() == {
        "id": "alice",
        "name": "Alice",
        "profile": {"position": "Analyst", "interests": ["Health"], "location": "USA"},
    }


def test_lists_own_briefings_newest_first_without_markdown(client: TestClient) -> None:
    response = client.get("/api/v1/me/briefings", headers=as_user("alice"))
    assert response.status_code == 200
    assert response.json() == [
        {"id": "2025-05-06", "date": "2025-05-06", "headline": "# Alice newest"},
        {"id": "2025-05-05", "date": "2025-05-05", "headline": "# Alice older"},
    ]


def test_latest_is_the_newest_briefing(client: TestClient) -> None:
    response = client.get("/api/v1/me/briefings/latest", headers=as_user("alice"))
    assert response.status_code == 200
    assert response.json()["id"] == "2025-05-06"
    assert response.json()["markdown"] == "# Alice newest"


def test_latest_is_404_when_user_has_no_briefings(client: TestClient) -> None:
    app.dependency_overrides[get_briefing_store] = lambda: InMemoryBriefingStore({})
    response = client.get("/api/v1/me/briefings/latest", headers=as_user("alice"))
    assert response.status_code == 404


def test_reads_one_briefing_by_id(client: TestClient) -> None:
    response = client.get("/api/v1/me/briefings/2025-05-05", headers=as_user("alice"))
    assert response.status_code == 200
    assert response.json()["markdown"] == "# Alice older"


def test_unknown_briefing_is_404(client: TestClient) -> None:
    response = client.get("/api/v1/me/briefings/2024-01-01", headers=as_user("alice"))
    assert response.status_code == 404


def test_cannot_read_another_users_briefing(client: TestClient) -> None:
    # Only Alice has a 2025-05-05 briefing, so Bob gets a 404 for that id.
    response = client.get("/api/v1/me/briefings/2025-05-05", headers=as_user("bob"))
    assert response.status_code == 404


def test_same_id_resolves_to_each_users_own_briefing(client: TestClient) -> None:
    response = client.get("/api/v1/me/briefings/2025-05-06", headers=as_user("bob"))
    assert response.json()["markdown"] == "# Bob newest"
    response = client.get("/api/v1/me/briefings", headers=as_user("bob"))
    assert [b["id"] for b in response.json()] == ["2025-05-06"]


def profile(**changes: object) -> dict[str, object]:
    body: dict[str, object] = {
        "position": "Analyst",
        "location": "USA",
        "interests": ["Health"],
    }
    return body | changes


def test_updating_the_profile_requires_a_user(client: TestClient) -> None:
    assert client.put(PROFILE, json=profile()).status_code == 401


def test_updates_own_profile_only(client: TestClient) -> None:
    users = InMemoryUserStore([ALICE, BOB])
    app.dependency_overrides[get_user_store] = lambda: users
    new = profile(position="Editor", location="Canada", interests=["Vaccines"])
    response = client.put(PROFILE, json=new, headers=as_user("alice"))
    assert response.status_code == 200
    assert response.json()["profile"] == new
    me = client.get("/api/v1/me", headers=as_user("alice")).json()
    assert me["profile"] == new
    bob = client.get("/api/v1/me", headers=as_user("bob")).json()
    assert bob["profile"] == BOB.profile.model_dump()


def test_profile_is_trimmed_and_interests_deduplicated(client: TestClient) -> None:
    body = profile(location=" UK ", interests=[" AI ", "ai", "Fintech"])
    response = client.put(PROFILE, json=body, headers=as_user("bob"))
    assert response.json()["profile"]["location"] == "UK"
    assert response.json()["profile"]["interests"] == ["AI", "Fintech"]


def test_an_empty_interest_list_is_allowed(client: TestClient) -> None:
    response = client.put(PROFILE, json=profile(interests=[]), headers=as_user("bob"))
    assert response.status_code == 200
    assert response.json()["profile"]["interests"] == []


@pytest.mark.parametrize(
    "changes",
    [
        {"position": "  "},
        {"location": ""},
        {"location": "x" * 81},
        {"interests": ["  "]},
        {"interests": ["x" * 81]},
        {"interests": [f"topic {i}" for i in range(MAX_INTERESTS + 1)]},
    ],
)
def test_rejects_an_invalid_profile(
    client: TestClient, changes: dict[str, object]
) -> None:
    response = client.put(PROFILE, json=profile(**changes), headers=as_user("bob"))
    assert response.status_code == 422


def test_rejects_a_profile_with_missing_fields(client: TestClient) -> None:
    response = client.put(PROFILE, json={"interests": ["AI"]}, headers=as_user("bob"))
    assert response.status_code == 422


class VanishingUserStore(InMemoryUserStore):
    """Finds the user at login, but they are gone by the time of the write."""

    def update_profile(self, user_id: str, profile: Profile) -> User | None:
        return None


def test_profile_update_is_404_if_the_user_is_gone(client: TestClient) -> None:
    app.dependency_overrides[get_user_store] = lambda: VanishingUserStore([ALICE])
    response = client.put(PROFILE, json=profile(), headers=as_user("alice"))
    assert response.status_code == 404
    assert response.json() == {"detail": "User not found"}


def test_production_wiring_serves_the_seed_data() -> None:
    """With no overrides, the routes read the file stores in backend/data."""
    with TestClient(app) as client:
        headers = as_user("startup-founder")
        assert client.get("/api/v1/me", headers=headers).status_code == 200
        latest = client.get("/api/v1/me/briefings/latest", headers=headers)
        assert latest.status_code == 200 and latest.json()["markdown"]
