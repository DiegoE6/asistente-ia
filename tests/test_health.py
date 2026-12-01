from fastapi.testclient import TestClient

from app.main import app
from app.routers import health

client = TestClient(app)


def test_health_con_base(monkeypatch):
    monkeypatch.setattr(health, "check_database", lambda: True)

    response = client.get("/health")

    assert response.status_code == 200
    assert response.json() == {"status": "ok", "app": "asistente-ia", "database": "ok"}


def test_health_sin_base(monkeypatch):
    monkeypatch.setattr(health, "check_database", lambda: False)

    response = client.get("/health")

    assert response.status_code == 200
    assert response.json()["status"] == "degradado"
    assert response.json()["database"] == "sin conexión"
