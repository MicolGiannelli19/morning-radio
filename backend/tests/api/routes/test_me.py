import pytest
from fastapi.testclient import TestClient

from app.api.deps import get_briefing_store, get_user_store
from app.main import app
from app.models import MAX_INTERESTS
from app.store import InMemoryBriefingStore, InMemoryUserStore
from tests.conftest import ALICE, BOB, as_user

INTERESTS = "/api/v1/me/profile/interests"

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


def test_updating_interests_requires_a_user(client: TestClient) -> None:
    assert client.put(INTERESTS, json={"interests": ["AI"]}).status_code == 401


def test_updates_own_interests_only(client: TestClient) -> None:
    users = InMemoryUserStore([ALICE, BOB])
    app.dependency_overrides[get_user_store] = lambda: users
    response = client.put(
        INTERESTS,
        json={"interests": ["Vaccines", "Drug pricing"]},
        headers=as_user("alice"),
    )
    assert response.status_code == 200
    assert response.json()["profile"]["interests"] == ["Vaccines", "Drug pricing"]
    me = client.get("/api/v1/me", headers=as_user("alice")).json()
    assert me["profile"]["interests"] == ["Vaccines", "Drug pricing"]
    bob = client.get("/api/v1/me", headers=as_user("bob")).json()
    assert bob["profile"]["interests"] == ["AI"]


def test_interests_are_trimmed_and_deduplicated(client: TestClient) -> None:
    response = client.put(
        INTERESTS,
        json={"interests": [" AI ", "ai", "Fintech"]},
        headers=as_user("bob"),
    )
    assert response.json()["profile"]["interests"] == ["AI", "Fintech"]


def test_an_empty_interest_list_is_allowed(client: TestClient) -> None:
    response = client.put(INTERESTS, json={"interests": []}, headers=as_user("bob"))
    assert response.status_code == 200
    assert response.json()["profile"]["interests"] == []


@pytest.mark.parametrize(
    "interests",
    [["  "], ["x" * 81], [f"topic {i}" for i in range(MAX_INTERESTS + 1)]],
)
def test_rejects_invalid_interests(client: TestClient, interests: list[str]) -> None:
    response = client.put(
        INTERESTS, json={"interests": interests}, headers=as_user("bob")
    )
    assert response.status_code == 422
