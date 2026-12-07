"""Scripts de la fase 10: simulador de la planta, receptor del webhook saliente y API keys."""

import argparse
import json

import pytest
from pydantic import SecretStr

from app.dependencies import get_event_repository
from app.integrations import signing
from app.integrations.worker import worker
from app.main import app
from scripts import api_keys, receptor_webhook, simular_alarma
from tests.fake_integrations import FakeEventRepository

SECRET = "secreto-de-prueba-con-mas-de-32-caracteres"


# --------------------------------------------------------------- receptor


def test_receptor_acepta_firma_valida():
    body = json.dumps({"tipo": "borrador_creado", "alarma": "E-214"}).encode()
    code, line = receptor_webhook.handle(SECRET, body, signing.sign(SECRET, body))
    assert code == 200 and "firma OK" in line and "E-214" in line


def test_receptor_rechaza_firma_mala_o_ausente():
    body = b'{"a":1}'
    assert receptor_webhook.handle(SECRET, body, None)[0] == 401
    assert receptor_webhook.handle(SECRET, body, signing.sign("otro" * 10, body))[0] == 401


def test_receptor_formato_slack():
    body = json.dumps({"text": "*Borrador automático*"}).encode()
    code, line = receptor_webhook.handle(SECRET, body, signing.sign(SECRET, body))
    assert code == 200 and "Slack" in line


# --------------------------------------------------------------- simulador


@pytest.fixture
def simulator(client, settings, plant_source, monkeypatch):
    """El simulador habla con la app de pruebas en vez de la red."""
    settings.webhook_secreto_entrante = SecretStr(SECRET)
    events = FakeEventRepository()
    app.dependency_overrides[get_event_repository] = lambda: events
    monkeypatch.setattr(worker, "wake", lambda: None)
    monkeypatch.setattr(simular_alarma, "get_settings", lambda: settings)

    def fake_request(url, method="GET", body=None, headers=None):
        path = url.removeprefix("http://127.0.0.1:8000")
        response = client.request(method, path, content=body, headers=headers or {})
        return response.status_code, response.json()

    monkeypatch.setattr(simular_alarma, "request", fake_request)
    return events


def args(**changes) -> argparse.Namespace:
    parsed = simular_alarma.argparse.Namespace(
        escenario="normal",
        url="http://127.0.0.1:8000",
        equipo="EX-03",
        alarma="E-214",
        severidad="alta",
        vibracion=8.2,
        temperatura=None,
        esperar=False,
        api_key=None,
        env_file=None,
    )
    for key, value in changes.items():
        setattr(parsed, key, value)
    return parsed


def test_simulador_escenarios_de_seguridad(simulator, capsys):
    assert simular_alarma.run(args(escenario="todos")) is True
    out = capsys.readouterr().out
    assert out.count("[OK ]") == 6 and "FALLÓ" not in out
    assert SECRET not in out  # nunca imprime el secreto
    assert len(simulator.items) == 1  # solo el duplicado se guardó (una vez)


def test_simulador_rafaga_manda_cinco_eventos_distintos(simulator):
    assert simular_alarma.run(args(escenario="rafaga")) is True
    assert len({e.evento_id for e in simulator.items.values()}) == 5


# --------------------------------------------------------------- api keys


def test_permisos_del_script():
    assert api_keys.parse_permisos("agente,lectura,admin") == ["lectura", "agente", "admin"]
    with pytest.raises(argparse.ArgumentTypeError):
        api_keys.parse_permisos("lectura,root")
    with pytest.raises(argparse.ArgumentTypeError):
        api_keys.parse_permisos("")


def test_simulator_reads_secret_from_env_file(tmp_path, monkeypatch):
    """Fase 11: --env-file firma con el secreto de ese archivo (p. ej. .env.prod)."""
    env_file = tmp_path / ".env.prueba"
    env_file.write_text("WEBHOOK_SECRETO_ENTRANTE=secreto-del-archivo\n", encoding="utf-8")
    monkeypatch.delenv("WEBHOOK_SECRETO_ENTRANTE", raising=False)
    seen: list[str] = []

    class SpyClient:
        def __init__(self, base_url, secret, api_key):
            seen.append(secret)
            raise SystemExit(0)

    monkeypatch.setattr(simular_alarma, "Client", SpyClient)
    with pytest.raises(SystemExit):
        simular_alarma.run(args(env_file=str(env_file)))
    assert seen == ["secreto-del-archivo"]
