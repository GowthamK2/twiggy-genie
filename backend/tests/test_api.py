
import pytest
from fastapi import FastAPI, HTTPException
from fastapi.testclient import TestClient
from pydantic import BaseModel

from backend.app.core.config import get_settings
from backend.app.core.exceptions import register_exception_handlers
from backend.app.main import app


@pytest.fixture
def client():
    with TestClient(app) as test_client:
        yield test_client


def test_root_endpoint(client):
    response = client.get("/")

    assert response.status_code == 200
    assert response.json()["name"] == "Twiggy Genie"
    assert response.json()["status"] == "running"


def test_health_endpoint(client):
    response = client.get("/health")

    assert response.status_code == 200
    assert response.json()["status"] == "healthy"


def test_versioned_health_endpoint(client):
    prefix = get_settings().api_prefix

    response = client.get(f"{prefix}/health")

    assert response.status_code == 200
    assert response.json()["service"] == "Twiggy Genie"


def test_swagger_documentation(client):
    response = client.get("/docs")

    assert response.status_code == 200
    assert "Swagger UI" in response.text


def test_redoc_documentation(client):
    response = client.get("/redoc")

    assert response.status_code == 200


def test_openapi_schema(client):
    response = client.get("/openapi.json")

    assert response.status_code == 200
    assert response.json()["info"]["title"] == "Twiggy Genie"


def test_unknown_endpoint(client):
    response = client.get("/nonexistent")

    assert response.status_code == 404
    assert response.json()["error"]["code"] == "HTTP_404"


def test_allowed_cors_origin(client):
    origin = "http://localhost:5173"

    response = client.get(
        "/health",
        headers={"Origin": origin},
    )

    assert response.status_code == 200
    assert response.headers["access-control-allow-origin"] == origin


def test_disallowed_cors_origin(client):
    response = client.get(
        "/health",
        headers={"Origin": "https://untrusted.example"},
    )

    assert "access-control-allow-origin" not in response.headers


def test_cors_preflight(client):
    response = client.options(
        "/health",
        headers={
            "Origin": "http://localhost:5173",
            "Access-Control-Request-Method": "GET",
        },
    )

    assert response.status_code == 200


class QuantityPayload(BaseModel):
    quantity: int


@pytest.fixture
def error_client():
    test_app = FastAPI(debug=False)

    register_exception_handlers(test_app)

    @test_app.post("/validate")
    def validate(payload: QuantityPayload):
        return payload

    @test_app.get("/failure")
    def failure():
        raise RuntimeError("Sensitive internal information")

    @test_app.get("/protected")
    def protected():
        raise HTTPException(
            status_code=401,
            detail="Authentication required",
            headers={"WWW-Authenticate": "Bearer"},
        )

    with TestClient(
        test_app,
        raise_server_exceptions=False,
    ) as test_client:
        yield test_client


def test_validation_error(error_client):
    response = error_client.post(
        "/validate",
        json={"quantity": "invalid"},
    )

    assert response.status_code == 422
    assert response.json()["error"]["code"] == "VALIDATION_ERROR"


def test_unexpected_error_hides_details(error_client):
    response = error_client.get("/failure")

    assert response.status_code == 500
    assert response.json()["error"]["code"] == "INTERNAL_SERVER_ERROR"
    assert "Sensitive internal information" not in response.text


def test_authentication_header_preserved(error_client):
    response = error_client.get("/protected")

    assert response.status_code == 401
    assert response.headers["www-authenticate"] == "Bearer"
