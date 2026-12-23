
from unittest.mock import MagicMock, patch

from fastapi.testclient import TestClient
from sqlalchemy.exc import OperationalError

from backend.app.api.readiness import check_database
from backend.app.core.config import get_settings
from backend.app.main import app

READY_URL = f"{get_settings().api_prefix}/ready"


def test_database_check_success():
    with patch(
        "backend.app.api.readiness.engine"
    ) as mock_engine:
        connection = MagicMock()

        mock_engine.connect.return_value.__enter__.return_value = (
            connection
        )

        connection.execute.return_value.scalar_one.return_value = 1

        assert check_database() is True


def test_database_check_unexpected_result():
    with patch(
        "backend.app.api.readiness.engine"
    ) as mock_engine:
        connection = MagicMock()

        mock_engine.connect.return_value.__enter__.return_value = (
            connection
        )

        connection.execute.return_value.scalar_one.return_value = 0

        assert check_database() is False


def test_database_check_connection_failure():
    with patch(
        "backend.app.api.readiness.engine"
    ) as mock_engine:
        mock_engine.connect.side_effect = OperationalError(
            None,
            None,
            Exception("Database unavailable"),
        )

        assert check_database() is False


def test_readiness_success():
    with (
        patch(
            "backend.app.api.readiness.check_database",
            return_value=True,
        ),
        TestClient(app) as client,
    ):
        response = client.get(READY_URL)

    assert response.status_code == 200
    assert response.json() == {
        "status": "ready",
        "database": "connected",
    }


def test_readiness_database_unavailable():
    with (
        patch(
            "backend.app.api.readiness.check_database",
            return_value=False,
        ),
        TestClient(app) as client,
    ):
        response = client.get(READY_URL)

    assert response.status_code == 503
    assert response.json() == {
        "status": "not_ready",
        "database": "unavailable",
    }


def test_liveness_independent_of_database():
    with (
        patch(
            "backend.app.api.readiness.check_database",
            return_value=False,
        ),
        TestClient(app) as client,
    ):
        response = client.get("/health")

    assert response.status_code == 200
    assert response.json()["status"] == "healthy"
