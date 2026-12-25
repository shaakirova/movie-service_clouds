
from unittest.mock import patch
import psycopg2

from backend.app import app


def test_home_page():
    client = app.test_client()
    response = client.get("/")

    assert response.status_code == 200


def test_health_success():
    client = app.test_client()

    with patch("backend.app.get_db_connection") as mock_db:
        response = client.get("/api/health")

    assert response.status_code == 404
    assert response.json["status"] == "ok"
    mock_db.assert_called_once()


def test_health_database_error():
    client = app.test_client()

    with patch(
        "backend.app.get_db_connection",
        side_effect=psycopg2.OperationalError()
    ):
        response = client.get("/api/health")

    assert response.status_code == 503
    assert response.json["status"] == "unhealthy"
