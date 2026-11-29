from fastapi.testclient import TestClient
from sqlalchemy.exc import OperationalError
from app import main


def test_ready(monkeypatch):
    monkeypatch.setattr(main, "check_database", lambda: True)
    response = TestClient(main.app).get("/api/v1/ready")
    assert response.status_code == 200
    assert response.json() == {"status": "ready"}
    assert response.headers["Cache-Control"] == "no-store"


def test_unavailable(monkeypatch):
    monkeypatch.setattr(main, "check_database", lambda: False)
    response = TestClient(main.app).get("/api/v1/ready")
    assert response.status_code == 503
    assert response.json() == {"status": "unavailable"}


def test_no_secret_in_error(monkeypatch):
    def fail():
        raise OperationalError(None, None, Exception("private credential"))
    monkeypatch.setattr(main, "check_database", fail)
    response = TestClient(main.app).get("/api/v1/ready")
    assert response.status_code == 503
    assert "private credential" not in response.text
