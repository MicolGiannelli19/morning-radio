from fastapi.testclient import TestClient


def test_lists_users_without_profiles(client: TestClient) -> None:
    response = client.get("/api/v1/login/users")
    assert response.status_code == 200
    assert response.json() == [
        {"id": "alice", "name": "Alice"},
        {"id": "bob", "name": "Bob"},
    ]
