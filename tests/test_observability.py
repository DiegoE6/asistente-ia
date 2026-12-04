"""Fase 8: bitácora, trazas, trace id, costo con caché, routing y feedback (sin Postgres)."""

import logging
from datetime import UTC, datetime

import pytest
from anthropic.types import Usage
from opentelemetry import trace
from opentelemetry.sdk.trace.export import SimpleSpanProcessor
from opentelemetry.sdk.trace.export.in_memory_span_exporter import InMemorySpanExporter

from app.llm.costs import calculate_usage
from app.main import app
from app.observability import bitacora
from app.observability.bitacora import BitacoraWriter
from app.observability.context import endpoint_name
from app.observability.llm import llm_call
from app.observability.metrics import Feedback
from app.routers.observability import get_observability_repository
from tests.fake_agent import reply, text, thinking, tool
from tests.fake_graph import route
from tests.test_agent import COUNT_SQL, ask, last
from tests.test_chat import parse_sse

TRACE_ID = "0123456789abcdef0123456789abcdef"


@pytest.fixture(scope="session")
def spans() -> InMemorySpanExporter:
    """Exportador en memoria colgado del proveedor global (lo configura `app.main`)."""
    exporter = InMemorySpanExporter()
    trace.get_tracer_provider().add_span_processor(SimpleSpanProcessor(exporter))
    return exporter


@pytest.fixture
def captured(spans):
    spans.clear()
    return spans


@pytest.fixture
def rows(monkeypatch) -> list[dict]:
    """Las filas que irían a la bitácora, sin Postgres."""
    queued: list[dict] = []
    monkeypatch.setattr(bitacora.writer, "enqueue", lambda url, row: queued.append(row))
    return queued


def usage(**fields) -> Usage:
    return Usage(input_tokens=fields.pop("input_tokens", 100), output_tokens=50, **fields)


# --- Costo con caché ---------------------------------------------------------------------


def test_costo_con_cache_en_haiku(settings):
    uso = calculate_usage(
        settings,
        "claude-haiku-5-5",
        usage(input_tokens=100, cache_creation_input_tokens=2000, cache_read_input_tokens=0),
        "prueba",
    )
    assert uso.tokens_entrada == 2100 and uso.tokens_cache_escritura == 2000
    assert uso.costo_usd == pytest.approx((100 * 0.10 + 2000 * 0.10 * 1.25 + 50 * 0.50) / 1e6)

    uso = calculate_usage(
        settings, "claude-haiku-5-5", usage(cache_read_input_tokens=2000), "prueba"
    )
    assert uso.tokens_cache_lectura == 2000
    assert uso.costo_usd == pytest.approx((100 * 0.10 + 2000 * 0.10 * 0.10 + 50 * 0.50) / 1e6)


def test_lectura_de_cache_en_sonnet_cuesta_005(settings):
    uso = calculate_usage(
        settings, "claude-sonnet-5-5", usage(cache_read_input_tokens=1000), "prueba"
    )
    assert uso.costo_usd == pytest.approx((100 * 2 + 1000 * 2 * 0.05 + 50 * 10) / 1e6)


# --- Bitácora ----------------------------------------------------------------------------


def test_llamada_observada_deja_fila_y_span(settings, rows, captured):
    settings.bitacora_activa = True
    with llm_call(settings, "claude-haiku-5-5", "router", prompt_version="router_v1") as call:
        uso = call.finish(usage(cache_read_input_tokens=600), "end_turn")

    [row] = rows
    assert row["nodo"] == "router" and row["prompt_version"] == "router_v1"
    assert row["cache_lectura"] == 600 and row["costo_usd"] == uso.costo_usd
    assert row["endpoint"] == "otro" and row["error"] is None
    assert len(row["trace_id"]) == 32
    [span] = captured.get_finished_spans()
    assert span.name == "claude router"
    assert span.attributes["gen_ai.request.model"] == "claude-haiku-5-5"
    assert span.attributes["gen_ai.usage.cache_read.input_tokens"] == 600
    assert span.attributes["openinference.span.kind"] == "LLM"


def test_error_queda_en_la_bitacora_y_en_el_span(settings, rows, captured):
    settings.bitacora_activa = True
    with pytest.raises(RuntimeError), llm_call(settings, "claude-haiku-5-5", "chat"):
        raise RuntimeError("se cayó")

    [row] = rows
    assert row["error"] == "RuntimeError: se cayó" and row["tokens_entrada"] == 0
    [span] = captured.get_finished_spans()
    assert span.status.status_code == trace.StatusCode.ERROR


def test_bitacora_apagada_no_escribe(settings, rows):
    settings.bitacora_activa = False
    with llm_call(settings, "claude-haiku-5-5", "chat") as call:
        call.finish(usage(), "end_turn")
    assert rows == []


def test_pregunta_recortada_o_apagada(agent_client, agent_llm, settings, rows):
    settings.bitacora_activa = True
    agent_llm.messages.script = [reply(text("Hola."))]
    ask(agent_client, "x" * 300)
    assert rows[-1]["pregunta"] == "x" * 200
    assert rows[-1]["endpoint"] == "v1" and rows[-1]["conversacion_id"]

    settings.bitacora_guardar_pregunta = False
    agent_llm.messages.script = [reply(text("Hola."))]
    ask(agent_client, "otra pregunta")
    assert rows[-1]["pregunta"] is None


def test_postgres_caido_no_rompe_nada(caplog):
    writer = BitacoraWriter()
    with caplog.at_level(logging.ERROR):
        # Puerto 1: la conexión se rechaza al instante.
        writer.enqueue("postgresql://nadie@127.0.0.1:1/nada", {"trace_id": TRACE_ID})
        assert writer.flush(timeout_s=10)
    assert "No se pudo escribir en la bitácora" in caplog.text


def test_flush_sin_filas_no_espera():
    assert BitacoraWriter().flush() is True


def test_nombre_del_endpoint():
    assert endpoint_name("/v1/agente") == "v1"
    assert endpoint_name("/v2/agente/abc/reanudar") == "v2"
    assert endpoint_name("/v1/manuales/123/ocr") == "ocr"
    assert endpoint_name("/v1/manuales/preguntar") == "preguntar"
    assert endpoint_name("/health") == "otro"


# --- Trace id y trazas -------------------------------------------------------------------


def test_trace_id_en_header_evento_bitacora_y_spans(
    agent_client, agent_llm, settings, rows, captured, store
):
    settings.bitacora_activa = True
    agent_llm.messages.script = [
        reply(tool("consultar_historial", {"sql": COUNT_SQL, "proposito": "contar"})),
        reply(text("Listo.")),
    ]
    response = agent_client.post("/v1/agente", json={"mensaje": "¿cuántas?"})
    trace_id = response.headers["X-Trace-Id"]

    uso = last(parse_sse(response.text), "uso")
    assert uso["trace_id"] == trace_id
    assert {row["trace_id"] for row in rows} == {trace_id}
    finished = captured.get_finished_spans()
    assert {format(s.context.trace_id, "032x") for s in finished} == {trace_id}
    by_name = {s.name: s for s in finished}
    assert "claude agente" in by_name
    sql_span = by_name["herramienta consultar_historial"]
    assert "ordenes_trabajo" in sql_span.attributes["db.query.text"]
    assert sql_span.attributes["openinference.span.kind"] == "TOOL"
    # El mensaje guardado del asistente lleva el trace id (para votar al recargar).
    (conversation_id,) = store.conversations.stored
    assert store.conversations.stored[conversation_id][-1].uso["trace_id"] == trace_id


def test_v2_spans_de_nodos_con_el_mismo_trace(graph_client, graph_llm, captured):
    graph_llm.script(router=[route()], sintesis=[reply(text("Hola, ¿en qué te ayudo?"))])
    response = graph_client.post("/v2/agente", json={"mensaje": "hola"})
    trace_id = response.headers["X-Trace-Id"]

    assert last(parse_sse(response.text), "uso")["trace_id"] == trace_id
    finished = captured.get_finished_spans()
    names = {s.name for s in finished}
    assert {"nodo router", "claude router", "nodo sintesis", "claude sintesis"} <= names
    assert {format(s.context.trace_id, "032x") for s in finished} == {trace_id}
    by_name = {s.name: s for s in finished}
    # La llamada a Claude del router es hija del span del nodo router.
    assert by_name["claude router"].parent.span_id == by_name["nodo router"].context.span_id


# --- Routing -----------------------------------------------------------------------------


def test_routing_sube_a_sonnet_en_preguntas_mixtas(agent_client, agent_llm, settings):
    settings.routing_mixtas = True
    agent_llm.messages.script = [
        reply(thinking(), tool("buscar_manual", {"consulta": "E-214 bearing"})),
        reply(thinking(), tool("consultar_historial", {"sql": COUNT_SQL, "proposito": "contar"})),
        reply(text("Combinado.")),
    ]
    events = ask(agent_client, "¿qué dice el manual y cuántas veces pasó?")

    models = [c["model"] for c in agent_llm.messages.calls]
    assert models == ["claude-haiku-5-5", "claude-haiku-5-5", "claude-sonnet-5-5"]
    # Al cambiar de modelo, los bloques de thinking del otro modelo no se reenvían.
    third = agent_llm.messages.calls[2]["messages"]
    assert not any(
        isinstance(m["content"], list) and any(b.get("type") == "thinking" for b in m["content"])
        for m in third
    )
    assert last(events, "uso")["modelos"] == ["claude-haiku-5-5", "claude-sonnet-5-5"]


def test_sin_routing_se_queda_en_haiku(agent_client, agent_llm, settings):
    settings.routing_mixtas = False
    agent_llm.messages.script = [
        reply(tool("buscar_manual", {"consulta": "E-214 bearing"})),
        reply(tool("consultar_historial", {"sql": COUNT_SQL, "proposito": "contar"})),
        reply(text("Combinado.")),
    ]
    ask(agent_client, "¿qué dice el manual y cuántas veces pasó?")
    assert {c["model"] for c in agent_llm.messages.calls} == {"claude-haiku-5-5"}


# --- Feedback ----------------------------------------------------------------------------


class FakeObservabilityRepository:
    def __init__(self) -> None:
        self.votes: dict[str, Feedback] = {}

    def save_feedback(self, trace_id, conversacion_id, valor, comentario) -> Feedback:
        now = datetime.now(UTC)
        previous = self.votes.get(trace_id)
        self.votes[trace_id] = Feedback(
            trace_id=trace_id,
            conversacion_id=conversacion_id,
            valor=valor,
            comentario=comentario,
            creado_en=previous.creado_en if previous else now,
            actualizado_en=now,
        )
        return self.votes[trace_id]


@pytest.fixture
def observability(client):
    repo = FakeObservabilityRepository()
    app.dependency_overrides[get_observability_repository] = lambda: repo
    return repo


def test_voto_se_reemplaza(client, observability):
    first = client.post("/v1/feedback", json={"trace_id": TRACE_ID, "valor": 1})
    assert first.status_code == 200 and first.json()["valor"] == 1
    second = client.post(
        "/v1/feedback", json={"trace_id": TRACE_ID, "valor": -1, "comentario": "  mal dato  "}
    )
    assert second.json()["valor"] == -1 and second.json()["comentario"] == "mal dato"
    assert len(observability.votes) == 1


@pytest.mark.parametrize(
    "body",
    [
        {"trace_id": TRACE_ID, "valor": 0},
        {"trace_id": "no-es-un-trace", "valor": 1},
        {"trace_id": TRACE_ID, "valor": 1, "comentario": "x" * 501},
    ],
)
def test_voto_invalido_422(client, observability, body):
    assert client.post("/v1/feedback", json=body).status_code == 422
