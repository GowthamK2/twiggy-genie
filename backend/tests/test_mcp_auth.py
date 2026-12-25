
from uuid import uuid4

import pytest
from fastapi.testclient import TestClient

from backend.app.main import app
from backend.app.mcp.auth import (
    MCPAuthenticationError,
    get_mcp_identity,
)
from backend.app.mcp.server import create_mcp_runtime
from backend.app.security.tokens import create_access_token


def test_factory_creates_independent_servers():
    first = create_mcp_runtime()
    second = create_mcp_runtime()

    assert first.server is not second.server

    assert (
        first.server.session_manager
        is not second.server.session_manager
    )

    assert (
        first.application
        is not second.application
    )


def test_repeated_application_lifespan():
    with TestClient(app) as client:
        first = app.state.mcp_runtime

        assert first is not None

        response = client.get("/health")

        assert response.status_code == 200

    assert app.state.mcp_runtime is None

    with TestClient(app) as client:
        second = app.state.mcp_runtime

        assert second is not None
        assert second is not first

        assert (
            second.server.session_manager
            is not first.server.session_manager
        )

        response = client.get("/health")

        assert response.status_code == 200

    assert app.state.mcp_runtime is None


def test_identity_unavailable_outside_request():
    with pytest.raises(MCPAuthenticationError):
        get_mcp_identity()


@pytest.mark.parametrize(
    "method",
    ["GET", "POST", "DELETE"],
)
def test_missing_bearer_token(method):
    with TestClient(app) as client:
        response = client.request(
            method,
            "/mcp",
            follow_redirects=False,
        )

    assert response.status_code == 401

    assert (
        response.headers["www-authenticate"]
        == "Bearer"
    )

    assert (
        response.headers["cache-control"]
        == "no-store"
    )


@pytest.mark.parametrize(
    "authorization",
    [
        "Bearer",
        "Bearer invalid-token",
        "Basic invalid-token",
        "Bearer invalid extra",
        "",
    ],
)
def test_invalid_authorization_header(
    authorization,
):
    with TestClient(app) as client:
        response = client.get(
            "/mcp",
            headers={
                "Authorization": authorization,
            },
            follow_redirects=False,
        )

    assert response.status_code == 401


def test_unknown_user_token_rejected():
    token = create_access_token(uuid4())

    with TestClient(app) as client:
        response = client.get(
            "/mcp",
            headers={
                "Authorization": f"Bearer {token}",
            },
        )

    assert response.status_code == 401
    assert token not in response.text


def test_duplicate_authorization_rejected():
    with TestClient(app) as client:
        response = client.get(
            "/mcp",
            headers=[
                ("Authorization", "Bearer first"),
                ("Authorization", "Bearer second"),
            ],
        )

    assert response.status_code == 401


def test_mcp_unavailable_without_lifespan():
    with TestClient(app) as client:
        assert client.get("/health").status_code == 200

    client = TestClient(app)

    try:
        response = client.get("/mcp")

        assert response.status_code == 503

    finally:
        client.close()
