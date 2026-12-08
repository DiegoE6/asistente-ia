"""Scripts de operación de la fase 11 (respaldo, restauración y verificación), sin Docker."""

import pytest

from scripts.respaldo import Compose, parse_counts
from scripts.restaurar import SAFE_NAME, compare_counts, restore_and_check
from scripts.verificar_prod import (
    REQUIRED_HEADERS,
    Response,
    basic_auth,
    missing_security_headers,
    run_checks,
)


def test_compose_commands_use_prod_file_and_env():
    compose = Compose("docker-compose.prod.yml", ".env.prod")
    assert compose.exec("db", "pg_dump") == [
        "docker",
        "compose",
        "-f",
        "docker-compose.prod.yml",
        "--env-file",
        ".env.prod",
        "exec",
        "-T",
        "db",
        "pg_dump",
    ]
    psql = compose.psql("postgres", "select 1")
    assert psql[-5:] == ["-v", "ON_ERROR_STOP=1", "-At", "-c", "select 1"]


def test_parse_counts_from_psql_output():
    assert parse_counts("api_keys|2\nfuentes|1\n\n") == {"api_keys": 2, "fuentes": 1}


def test_compare_counts_detects_missing_and_different_tables():
    assert compare_counts({"a": 1, "b": 2}, {"a": 1, "b": 2}) == []
    problems = compare_counts({"a": 1, "b": 2}, {"a": 1, "b": 3, "c": 0})
    assert problems == ["b: respaldo 2, restaurada 3", "c: respaldo None, restaurada 0"]


@pytest.mark.parametrize("name", ["asistente_restaurada", "prueba_1"])
def test_safe_names(name):
    assert SAFE_NAME.match(name)


@pytest.mark.parametrize("name", ["Prueba", "x; drop database asistente", "1abc", ""])
def test_unsafe_names(name):
    assert not SAFE_NAME.match(name)


def test_restore_refuses_production_name(tmp_path):
    with pytest.raises(SystemExit, match="inválido"):
        restore_and_check(Compose(), tmp_path, "asistente", drop_after=True)


def good_headers() -> dict[str, str]:
    return {
        "strict-transport-security": "max-age=31536000",
        "x-content-type-options": "nosniff",
        "x-frame-options": "DENY",
        "referrer-policy": "strict-origin-when-cross-origin",
        "content-security-policy": "default-src 'self'; script-src 'self'",
        "permissions-policy": "camera=(), microphone=()",
    }


def test_security_headers_complete():
    assert missing_security_headers(good_headers()) == []


def test_security_headers_missing_and_forbidden():
    headers = good_headers()
    del headers["x-frame-options"]
    headers["server"] = "Caddy"
    assert missing_security_headers(headers) == ["x-frame-options", "sobra server"]
    assert len(REQUIRED_HEADERS) == 6


def test_basic_auth_header():
    assert basic_auth("diego", "clave") == "Basic ZGllZ286Y2xhdmU="


class FakeClient:
    """Responde como el proxy bien configurado."""

    def __init__(self, ok: bool = True):
        self.ok = ok

    def get(self, path, headers=None):
        auth = (headers or {}).get("Authorization")
        if path in ("/docs", "/health", "/openapi.json"):
            return Response(404, good_headers())
        if path.startswith("/v1/"):
            if (headers or {}).get("X-API-Key") == "buena":
                return Response(200, good_headers())
            return Response(401 if self.ok else 200, good_headers())
        if auth == basic_auth("u", "p"):
            return Response(200, good_headers())
        return Response(401, {**good_headers(), "www-authenticate": 'Basic realm="restricted"'})

    def get_http(self, path):
        return Response(308, {"location": "https://asistente.localhost/"})


def test_run_checks_all_pass(monkeypatch):
    monkeypatch.setattr("scripts.verificar_prod.port_closed", lambda port: True)
    checks = run_checks(FakeClient(), None, "u", "p", "buena")
    assert all(c.ok for c in checks), [c for c in checks if not c.ok]
    assert any("contraseña -> 200" in c.nombre for c in checks)


def test_run_checks_detects_open_api_and_port(monkeypatch):
    monkeypatch.setattr("scripts.verificar_prod.port_closed", lambda port: port != 5432)
    checks = run_checks(FakeClient(ok=False), None, None, None, None)
    failed = {c.nombre for c in checks if not c.ok}
    assert failed == {"API sin key -> 401", "Puerto 5432 cerrado en esta máquina"}


def test_published_services_from_compose_ps():
    from scripts.verificar_prod import published_services

    lines = "\n".join(
        [
            '{"Service":"caddy","Publishers":[{"PublishedPort":443},{"PublishedPort":0}]}',
            '{"Service":"api","Publishers":[{"PublishedPort":0,"TargetPort":8000}]}',
            '{"Service":"db","Publishers":null}',
        ]
    )
    assert published_services(lines) == {"caddy"}
    assert published_services('[{"Service":"db","Publishers":[{"PublishedPort":5432}]}]') == {"db"}
