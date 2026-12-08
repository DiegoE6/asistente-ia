"""API keys (hash, permisos, revocada), rate limiting GCRA (429 con Retry-After) y versionado."""

from datetime import UTC, datetime, timedelta

import pytest
from fastapi import Response

from app.integrations.access import (
    get_clock,
    get_key_lookup,
    get_rate_limiter,
    rate_bucket,
    required_permission,
)
from app.integrations.api_keys import generate, hash_key
from app.integrations.rate_limit import Limit, MemoryRateLimiter, gcra
from app.main import app
from app.versioning import mark_deprecated
from tests.fake_integrations import FakeClock, FakeKeys

# --------------------------------------------------------------- keys


def test_formato_y_hash_de_la_key():
    key, prefijo = generate()
    assert key.startswith(f"aia_{prefijo}_") and len(prefijo) == 8
    assert len(key) > 40
    digest = hash_key(key)
    assert len(digest) == 64 and key not in digest
    assert hash_key(key) == digest  # determinista: se busca por el hash
    assert generate()[0] != key


@pytest.mark.parametrize(
    ("method", "path", "permiso"),
    [
        ("GET", "/health", None),
        ("GET", "/docs", None),
        ("GET", "/openapi.json", None),
        ("POST", "/mcp", None),
        ("GET", "/v1/ordenes-borrador", "lectura"),
        ("GET", "/v1/eventos", "lectura"),
        ("GET", "/v1/riesgo", "lectura"),
        ("POST", "/v1/manuales/buscar", "lectura"),
        ("POST", "/v1/agente", "agente"),
        ("POST", "/v2/agente", "agente"),
        ("POST", "/v1/chat", "agente"),
        ("POST", "/v1/manuales/preguntar", "agente"),
        ("POST", "/v1/reportes/estructurar", "agente"),
        ("POST", "/v1/feedback", "agente"),
        ("POST", "/v1/webhooks/alarmas", "webhooks"),
        ("POST", "/v1/fuentes", "admin"),
        ("DELETE", "/v1/fuentes/abc", "admin"),
        ("POST", "/v1/manuales", "admin"),
        ("POST", "/v1/manuales/abc/ocr", "admin"),
        ("POST", "/v1/manuales/abc/reindexar", "admin"),
        ("POST", "/v1/ordenes-borrador/abc/confirmar", "admin"),
        ("POST", "/v1/ordenes-borrador/abc/descartar", "admin"),
        ("POST", "/v2/agente/abc/reanudar", "admin"),
        ("POST", "/v1/entregas/abc/reintentar", "admin"),
    ],
)
def test_permiso_por_ruta(method, path, permiso):
    assert required_permission(method, path) == permiso


@pytest.fixture
def keys(client, settings) -> FakeKeys:
    fake = FakeKeys()
    app.dependency_overrides[get_key_lookup] = lambda: fake.lookup
    settings.requiere_api_key = True
    return fake


def test_sin_key_401_y_health_publico(client, keys):
    response = client.get("/v1/ordenes-borrador")
    assert response.status_code == 401
    assert response.headers["WWW-Authenticate"] == "ApiKey"
    assert client.get("/health").status_code == 200


def test_key_invalida_o_revocada_401(client, keys):
    assert client.get("/v1/fuentes", headers={"X-API-Key": "aia_xxx_yyy"}).status_code == 401
    revoked = keys.add("lectura", revocada=True)
    assert client.get("/v1/fuentes", headers={"X-API-Key": revoked}).status_code == 401


def test_permisos_lectura_no_alcanza_para_admin_ni_agente(client, keys, agent_client):
    lectura = {"X-API-Key": keys.add("lectura")}
    assert client.get("/v1/ordenes-borrador", headers=lectura).status_code == 200
    confirm = client.post(
        "/v1/ordenes-borrador/00000000-0000-0000-0000-000000000000/confirmar",
        json={"resuelto_por": "Ana"},
        headers=lectura,
    )
    assert confirm.status_code == 403
    assert "admin" in confirm.json()["detail"]
    assert client.post("/v1/agente", json={}, headers=lectura).status_code == 403


def test_key_de_la_interfaz_con_lectura_agente_y_admin(client, keys, agent_client):
    web = {"X-API-Key": keys.add("lectura", "agente", "admin")}
    assert client.get("/v1/ordenes-borrador", headers=web).status_code == 200
    # Pasa el control de acceso: el 404 es del endpoint (ese borrador no existe).
    confirm = client.post(
        "/v1/ordenes-borrador/00000000-0000-0000-0000-000000000000/confirmar",
        json={"resuelto_por": "Ana"},
        headers=web,
    )
    assert confirm.status_code == 404


def test_sin_requerir_key_igual_se_valida_si_llega(client, settings):
    fake = FakeKeys()
    app.dependency_overrides[get_key_lookup] = lambda: fake.lookup
    assert settings.requiere_api_key is False
    assert client.get("/v1/fuentes").status_code == 200
    assert client.get("/v1/fuentes", headers={"X-API-Key": "aia_mala"}).status_code == 401


# --------------------------------------------------------------- GCRA


NOW = datetime(2026, 12, 7, 12, 0, tzinfo=UTC)


def test_gcra_rafaga_y_luego_ritmo_constante():
    limit = Limit(por_minuto=10, rafaga=3)  # una cada 6 s, hasta 3 seguidas
    limiter = MemoryRateLimiter()
    results = [limiter.check("k", limit, NOW).permitido for _ in range(4)]
    assert results == [True, True, True, False]
    # Retry-After exacto: el TAT quedó en NOW+18 s; la tolerancia es 12 s -> esperar 6 s.
    assert limiter.check("k", limit, NOW).retry_after_s == 6
    assert limiter.check("k", limit, NOW + timedelta(seconds=6)).permitido
    assert not limiter.check("k", limit, NOW + timedelta(seconds=6)).permitido


def test_gcra_claves_independientes():
    limit = Limit(por_minuto=60, rafaga=1)
    limiter = MemoryRateLimiter()
    assert limiter.check("a", limit, NOW).permitido
    assert limiter.check("b", limit, NOW).permitido
    assert not limiter.check("a", limit, NOW).permitido


def test_gcra_redondea_retry_after_hacia_arriba():
    limit = Limit(por_minuto=7, rafaga=1)  # 8.57 s entre peticiones
    decision, tat = gcra(None, NOW, limit)
    assert decision.permitido
    decision, _ = gcra(tat, NOW, limit)
    assert not decision.permitido and decision.retry_after_s == 9


def test_grupos_de_rate_limit(settings):
    assert rate_bucket("POST", "/v1/agente", settings)[0] == "agente"
    assert rate_bucket("POST", "/v2/agente/abc/reanudar", settings)[0] == "agente"
    assert rate_bucket("POST", "/v1/webhooks/alarmas", settings)[0] == "webhooks"
    assert rate_bucket("GET", "/v1/eventos", settings) is None
    assert rate_bucket("POST", "/v1/fuentes", settings) is None


def test_429_con_retry_after_en_el_agente(client, settings):
    limiter = MemoryRateLimiter()
    clock = FakeClock(NOW)
    app.dependency_overrides[get_rate_limiter] = lambda: limiter
    app.dependency_overrides[get_clock] = lambda: clock
    # Cuerpo vacío: el control de acceso corre antes y el endpoint responde 422.
    codes = [client.post("/v1/agente", json={}).status_code for _ in range(3)]
    assert codes == [422, 422, 422]
    blocked = client.post("/v1/agente", json={})
    assert blocked.status_code == 429
    assert blocked.headers["Retry-After"] == "6"
    # Otros endpoints no se afectan.
    assert client.get("/v1/fuentes").status_code == 200
    clock.advance(seconds=6)
    assert client.post("/v1/agente", json={}).status_code == 422


def test_rate_limit_por_key_y_no_por_ip(client, settings):
    fake = FakeKeys()
    a, b = fake.add("agente"), fake.add("agente")
    app.dependency_overrides[get_key_lookup] = lambda: fake.lookup
    limiter = MemoryRateLimiter()
    app.dependency_overrides[get_rate_limiter] = lambda: limiter
    app.dependency_overrides[get_clock] = lambda: FakeClock(NOW)
    settings.limite_agente_rafaga = 1
    assert client.post("/v1/agente", json={}, headers={"X-API-Key": a}).status_code == 422
    assert client.post("/v1/agente", json={}, headers={"X-API-Key": a}).status_code == 429
    assert client.post("/v1/agente", json={}, headers={"X-API-Key": b}).status_code == 422


# --------------------------------------------------------------- versionado


def test_politica_de_versiones_en_openapi(client):
    description = client.get("/openapi.json").json()["info"]["description"]
    assert "`/v1` es estable" in description and "Sunset" in description
    schemes = client.get("/openapi.json").json()["components"]["securitySchemes"]
    assert any(s.get("name") == "X-API-Key" for s in schemes.values())


def test_headers_de_obsolescencia():
    response = Response()
    mark_deprecated(
        response,
        since=datetime(2027, 1, 1, tzinfo=UTC),
        sunset=datetime(2027, 4, 1, tzinfo=UTC),
        successor="/v2/agente",
    )
    assert response.headers["Deprecation"] == "@1798761600"
    assert response.headers["Sunset"] == "Thu, 01 Apr 2027 00:00:00 GMT"
    assert response.headers["Link"] == '</v2/agente>; rel="successor-version"'
