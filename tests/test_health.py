from fastapi.testclient import TestClient

from app.config import Settings
from app.main import app
from app.routers import health

client = TestClient(app)


def _settings(api_key: str | None) -> Settings:
    # _env_file=None: las pruebas no leen el .env real (ni la clave real).
    return Settings(_env_file=None, anthropic_api_key=api_key)


def test_health_con_base(monkeypatch):
    monkeypatch.setattr(health, "check_database", lambda: True)
    monkeypatch.setattr(health, "index_status", lambda: "al día")
    monkeypatch.setattr(health, "get_settings", lambda: _settings("sk-ant-prueba"))

    response = client.get("/health")

    assert response.status_code == 200
    assert response.json() == {
        "status": "ok",
        "app": "asistente-ia",
        "database": "ok",
        "ia": "configurada",
        "indice": "al día",
    }


def test_health_sin_base(monkeypatch):
    monkeypatch.setattr(health, "check_database", lambda: False)
    monkeypatch.setattr(health, "get_settings", lambda: _settings(None))

    response = client.get("/health")

    assert response.status_code == 200
    assert response.json()["status"] == "degradado"
    assert response.json()["database"] == "sin conexión"
    assert response.json()["ia"] == "sin clave"
    assert response.json()["indice"] == "sin conexión"  # sin base no se consulta el índice


def test_clave_vacia_cuenta_como_no_configurada():
    assert _settings("   ").ia_configurada is False
