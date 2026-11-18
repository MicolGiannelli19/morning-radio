"""The OpenAPI schema is the API's contract: check it says what the code does."""

from typing import Any

import pytest

from app.main import app

SCHEMA = app.openapi()
OPERATIONS = [
    (method.upper(), path, operation)
    for path, methods in SCHEMA["paths"].items()
    for method, operation in methods.items()
]
ME_OPERATIONS = [op for op in OPERATIONS if op[1].startswith("/api/v1/me")]


def test_every_route_is_versioned() -> None:
    assert all(path.startswith("/api/v1/") for _, path, _ in OPERATIONS)


def test_operation_ids_are_unique() -> None:
    """Client generators name functions after these, so a clash breaks them."""
    ids = [op["operationId"] for _, _, op in OPERATIONS]
    assert len(ids) == len(set(ids))


def test_stub_login_is_a_declared_security_scheme() -> None:
    schemes = SCHEMA["components"]["securitySchemes"]
    assert schemes == {
        "APIKeyHeader": {
            "type": "apiKey",
            "in": "header",
            "name": "X-User-Id",
            "description": "Stub login: the id of the user to act as.",
        }
    }


@pytest.mark.parametrize(
    "operation",
    [op for _, _, op in ME_OPERATIONS],
    ids=[f"{m} {p}" for m, p, _ in ME_OPERATIONS],
)
def test_me_routes_are_protected_and_declare_401(operation: dict[str, Any]) -> None:
    assert operation["security"] == [{"APIKeyHeader": []}]
    error = operation["responses"]["401"]["content"]["application/json"]["schema"]
    assert error == {"$ref": "#/components/schemas/ErrorResponse"}


def test_routes_outside_me_are_public() -> None:
    public = [(m, p) for m, p, op in OPERATIONS if "security" not in op]
    assert public == [("GET", "/api/v1/health"), ("GET", "/api/v1/login/users")]


@pytest.mark.parametrize(
    ("method", "path"),
    [
        ("PUT", "/api/v1/me/profile"),
        ("GET", "/api/v1/me/briefings/latest"),
        ("GET", "/api/v1/me/briefings/{briefing_id}"),
    ],
)
def test_routes_that_can_404_declare_it(method: str, path: str) -> None:
    assert "404" in SCHEMA["paths"][path][method.lower()]["responses"]
