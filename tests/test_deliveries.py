"""Webhook saliente: firma, reintentos con backoff exponencial (reloj falso), dead letter,
reintento manual, formato Slack y envío HTTP real a un servidor local."""

import json
import threading
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from uuid import uuid4

import pytest
from pydantic import SecretStr

from app.dependencies import get_delivery_repository
from app.integrations import signing
from app.integrations.deliveries import backoff, body_for, http_send, process_due
from app.integrations.worker import worker
from app.main import app
from tests.fake_integrations import FakeClock, FakeDeliveryRepository, ScriptedSender

SALIDA = "secreto-de-salida-con-mas-de-32-caracteres"
PAYLOAD = {
    "tipo": "borrador_creado",
    "borrador_id": "b1",
    "evento_id": "scada-0001",
    "equipo": "EX-03",
    "alarma": "E-214",
    "prioridad": "critica",
    "lecturas_texto": "vibración 8.2 mm/s",
    "resumen": "Rodamiento desgastado.",
    "url_bandeja": "http://localhost:3000/ordenes?borrador=b1",
}


@pytest.fixture
def clock() -> FakeClock:
    return FakeClock()


@pytest.fixture
def repo(clock) -> FakeDeliveryRepository:
    return FakeDeliveryRepository(clock)


@pytest.fixture
def salida(settings):
    settings.webhook_secreto_salida = SecretStr(SALIDA)
    return settings


def enqueue(repo, formato: str = "json"):
    return repo.enqueue(
        borrador_id=uuid4(),
        evento_id=uuid4(),
        url="http://receptor.local/hook",
        formato=formato,
        payload=PAYLOAD,
        max_intentos=5,
    )


def test_backoff_exponencial():
    assert [backoff(i).total_seconds() / 60 for i in range(1, 5)] == [1, 2, 4, 8]


def test_entrega_exitosa_firmada(repo, salida, clock):
    delivery = enqueue(repo)
    sender = ScriptedSender(204)
    assert process_due(repo, salida, clock, sender) == 1
    _, body, headers = sender.calls[0]
    assert json.loads(body) == PAYLOAD
    signing.verify(SALIDA, headers["X-Firma"], body, now=clock().timestamp())
    assert headers["X-Entrega-Id"] == str(delivery.id)
    stored = repo.get(delivery.id)
    assert stored.estado == "entregada" and stored.ultimo_codigo == 204
    assert stored.entregado_en == clock()


def test_reintentos_con_backoff_y_dead_letter(repo, salida, clock):
    delivery = enqueue(repo)
    sender = ScriptedSender(500, None, 503, 500, 502)
    waits = []
    for _ in range(5):
        assert process_due(repo, salida, clock, sender) == 1
        # Antes de que venza, no se vuelve a intentar.
        assert process_due(repo, salida, clock, sender) == 0
        stored = repo.get(delivery.id)
        waits.append((stored.proximo_intento_en - clock()).total_seconds() / 60)
        clock.advance(seconds=(stored.proximo_intento_en - clock()).total_seconds())

    assert waits == [1, 2, 4, 8, 0]
    stored = repo.get(delivery.id)
    assert stored.estado == "fallida" and stored.intentos == 5
    assert [a.codigo for a in repo.attempts(delivery.id)] == [500, None, 503, 500, 502]
    assert repo.attempts(delivery.id)[1].error == "Connection refused"
    clock.advance(hours=1)
    assert process_due(repo, salida, clock, sender) == 0  # una fallida ya no se intenta


def test_se_recupera_en_el_tercer_intento(repo, salida, clock):
    delivery = enqueue(repo)
    sender = ScriptedSender(500, 500, 200)
    for minutes in (0, 1, 2):
        clock.advance(minutes=minutes)
        process_due(repo, salida, clock, sender)
    assert repo.get(delivery.id).estado == "entregada"
    assert len(repo.attempts(delivery.id)) == 3


def test_reintento_manual_de_una_fallida(repo, salida, clock):
    delivery = enqueue(repo)
    repo.items[delivery.id] = delivery.model_copy(update={"estado": "fallida", "intentos": 5})
    retried = repo.retry(delivery.id, clock())
    assert retried.estado == "pendiente" and retried.intentos == 0
    process_due(repo, salida, clock, ScriptedSender(200))
    assert repo.get(delivery.id).estado == "entregada"


def test_formato_slack(repo, salida, clock):
    delivery = enqueue(repo, formato="slack")
    body = json.loads(body_for(delivery))
    assert list(body) == ["text"]
    assert "*Borrador automático* · E-214 en EX-03 (prioridad critica)" in body["text"]
    assert "<http://localhost:3000/ordenes?borrador=b1|Revisar en la bandeja>" in body["text"]


def test_sin_secreto_no_lleva_firma(repo, settings, clock):
    enqueue(repo)
    sender = ScriptedSender(200)
    process_due(repo, settings, clock, sender)
    assert "X-Firma" not in sender.calls[0][2]


# --------------------------------------------------------------- HTTP real (servidor local)


class _Handler(BaseHTTPRequestHandler):
    status = 200
    received: list[tuple[bytes, str | None]] = []

    def do_POST(self):  # noqa: N802 (nombre que pide http.server)
        length = int(self.headers.get("Content-Length", 0))
        _Handler.received.append((self.rfile.read(length), self.headers.get("X-Firma")))
        self.send_response(_Handler.status)
        if _Handler.status == 302:
            self.send_header("Location", "http://127.0.0.1:1/otro")
        self.end_headers()

    def log_message(self, *args):  # silencio en la salida de pytest
        pass


@pytest.fixture
def server():
    _Handler.received = []
    _Handler.status = 200
    httpd = ThreadingHTTPServer(("127.0.0.1", 0), _Handler)
    thread = threading.Thread(target=httpd.serve_forever, daemon=True)
    thread.start()
    yield f"http://127.0.0.1:{httpd.server_address[1]}/hook"
    httpd.shutdown()


def test_http_send_real(server):
    result = http_send(server, b'{"a":1}', {"X-Firma": "t=1,v1=x"}, 2.0)
    assert result.codigo == 200 and result.error is None
    assert _Handler.received == [(b'{"a":1}', "t=1,v1=x")]


def test_http_send_no_sigue_redirecciones(server):
    _Handler.status = 302
    result = http_send(server, b"{}", {}, 2.0)
    assert result.codigo == 302 and result.error == "HTTP 302"


def test_http_send_sin_servidor():
    result = http_send("http://127.0.0.1:1/hook", b"{}", {}, 1.0)
    assert result.codigo is None and result.error


# --------------------------------------------------------------- endpoints


@pytest.fixture
def api(client, repo, monkeypatch):
    app.dependency_overrides[get_delivery_repository] = lambda: repo
    wakes: list[int] = []
    monkeypatch.setattr(worker, "wake", lambda: wakes.append(1))
    client.wakes = wakes
    return client


def test_endpoint_reintentar(api, repo):
    delivery = enqueue(repo)
    assert api.post(f"/v1/entregas/{delivery.id}/reintentar").status_code == 409
    repo.items[delivery.id] = delivery.model_copy(update={"estado": "fallida", "intentos": 5})
    response = api.post(f"/v1/entregas/{delivery.id}/reintentar")
    assert response.status_code == 200 and response.json()["estado"] == "pendiente"
    assert api.wakes == [1]
    assert api.post(f"/v1/entregas/{uuid4()}/reintentar").status_code == 404


def test_endpoint_listar_entregas_e_intentos(api, repo, salida, clock):
    delivery = enqueue(repo)
    process_due(repo, salida, clock, ScriptedSender(500))
    (listed,) = api.get("/v1/entregas").json()
    assert listed["estado"] == "pendiente" and listed["ultimo_codigo"] == 500
    attempts = api.get(f"/v1/entregas/{delivery.id}/intentos").json()
    assert [a["codigo"] for a in attempts] == [500]
    assert api.get("/v1/entregas", params={"estado": "fallida"}).json() == []
