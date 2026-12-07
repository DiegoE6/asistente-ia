"""Qué pasa con una alarma ya recibida: diagnóstico, borrador creado por el código, anti-ruido,
presupuesto y tope diario. Sin Postgres ni Claude (fakes)."""

from datetime import UTC, datetime
from uuid import uuid4

import pytest
from pydantic import SecretStr

from app.integrations import signing
from app.integrations.deliveries import body_for, process_due
from app.integrations.diagnosis import AUTO_TOOLS, Diagnosis, agent_diagnoser, build_question
from app.integrations.events import AlarmEvent
from app.integrations.processor import ProcessorDeps, priority, process_event
from tests.fake_agent import reply, text
from tests.fake_integrations import (
    FakeClock,
    FakeDeliveryRepository,
    FakeEventRepository,
    ScriptedSender,
)

SALIDA = "secreto-de-salida-con-mas-de-32-caracteres"


class FakeDiagnoser:
    """Diagnóstico falso: cuenta las llamadas y devuelve un texto con una cita y una consulta."""

    def __init__(self, fail: bool = False) -> None:
        self.calls = 0
        self.fail = fail

    def __call__(self, event, ctx, source, path, on_conversation) -> Diagnosis:
        self.calls += 1
        conversation_id = uuid4()
        on_conversation(conversation_id)
        if self.fail:
            raise RuntimeError("Claude no responde")
        return Diagnosis(
            conversacion_id=conversation_id,
            texto="Rodamiento lado acople desgastado; regrasar y medir vibración [1].",
            citas=[{"numero": 1, "manual": "halverd-hx-90.pdf", "pagina": 8}],
            consultas=["SELECT COUNT(*) FROM ordenes_trabajo WHERE equipo = 'EX-03'"],
            costo_usd=0.0031,
            stop_reason="end_turn",
        )


@pytest.fixture
def clock() -> FakeClock:
    return FakeClock(datetime.now(UTC))


@pytest.fixture
def events() -> FakeEventRepository:
    return FakeEventRepository()


@pytest.fixture
def deliveries(clock) -> FakeDeliveryRepository:
    return FakeDeliveryRepository(clock)


@pytest.fixture
def diagnoser() -> FakeDiagnoser:
    return FakeDiagnoser()


@pytest.fixture
def deps(settings, store, source_repo, plant_source, events, deliveries, diagnoser, clock):
    store.drafts.clock = clock
    return ProcessorDeps(
        settings=settings,
        events=events,
        drafts=store.drafts,
        deliveries=deliveries,
        sources=source_repo,
        diagnose=diagnoser,
    )


def receive(deps, plant_source, evento_id: str = "scada-0001", **changes):
    """Simula lo que deja el webhook: un evento `recibido` que el hilo toma (`procesando`)."""
    fields = {
        "evento_id": evento_id,
        "equipo_codigo": "EX-03",
        "codigo_alarma": "E-214",
        "ocurrio_en": datetime.now(UTC),
        "severidad": "alta",
        "lecturas": {"vibracion_mm_s": 8.2},
    }
    fields.update(changes)
    deps.events.insert_if_new(AlarmEvent(**fields), "hash", plant_source.id, "trace")
    return deps.events.claim_next()


def test_crea_el_borrador_con_datos_del_evento_y_el_diagnostico(deps, plant_source, store):
    final = process_event(receive(deps, plant_source), deps)

    assert final.estado == "borrador_creado"
    assert final.usa_ia and final.costo_usd == pytest.approx(0.0031)
    draft = store.drafts.get(final.borrador_id)
    assert draft.origen == "alarma_automatica"
    assert draft.evento_id == final.id
    assert draft.estado == "borrador"  # una persona lo confirma
    assert draft.equipo_codigo == "EX-03" and draft.codigo_alarma == "E-214"
    assert draft.tipo == "correctiva"
    assert draft.prioridad == "critica"  # severidad alta en equipo de criticidad A
    assert draft.conversacion_id == final.conversacion_id
    assert "vibración 8.2 mm/s" in draft.justificacion
    assert "Rodamiento lado acople" in draft.justificacion
    assert "halverd-hx-90.pdf, pág. 8" in draft.justificacion
    assert "- SQL: `SELECT COUNT(*)" in draft.justificacion
    assert "LOTO" in draft.justificacion
    assert "Temperatura" not in draft.descripcion and "E-214" in draft.descripcion


@pytest.mark.parametrize(
    ("severidad", "criticidad", "esperada"),
    [
        ("alta", "A", "critica"),
        ("alta", "B", "alta"),
        ("media", "A", "media"),
        ("baja", "C", "baja"),
    ],
)
def test_prioridad_segun_severidad(severidad, criticidad, esperada):
    assert priority(severidad, criticidad) == esperada


def test_rafaga_de_cinco_iguales_crea_un_solo_borrador(deps, plant_source, store, diagnoser):
    finals = [process_event(receive(deps, plant_source, f"rafaga-000{i}"), deps) for i in range(5)]
    assert [f.estado for f in finals] == ["borrador_creado"] + ["sin_accion"] * 4
    assert len(store.drafts.items) == 1
    assert {f.borrador_id for f in finals} == {finals[0].borrador_id}
    assert "Agrupado" in finals[1].motivo
    assert diagnoser.calls == 1  # los agrupados no gastan en IA


def test_fuera_de_la_ventana_si_crea_otro(deps, plant_source, store, clock, settings):
    process_event(receive(deps, plant_source, "evento-0001"), deps)
    clock.advance(hours=settings.alarma_agrupar_horas + 0.1)
    second = process_event(receive(deps, plant_source, "evento-0002"), deps)
    assert second.estado == "borrador_creado"
    assert len(store.drafts.items) == 2


def test_si_el_borrador_ya_se_resolvio_crea_otro(deps, plant_source, store):
    first = process_event(receive(deps, plant_source, "evento-0001"), deps)
    store.drafts.resolve(first.borrador_id, "descartada", "Ana")
    second = process_event(receive(deps, plant_source, "evento-0002"), deps)
    assert second.estado == "borrador_creado" and second.borrador_id != first.borrador_id


def test_otra_alarma_del_mismo_equipo_no_se_agrupa(deps, plant_source, store):
    process_event(receive(deps, plant_source, "evento-0001"), deps)
    other = process_event(receive(deps, plant_source, "evento-0002", codigo_alarma="E-305"), deps)
    assert other.estado == "borrador_creado"


def test_sin_api_key_crea_el_borrador_sin_diagnostico(deps, plant_source, store):
    deps.diagnose = None
    final = process_event(receive(deps, plant_source), deps)
    assert final.estado == "borrador_creado" and not final.usa_ia
    assert "falta ANTHROPIC_API_KEY" in final.motivo
    draft = store.drafts.get(final.borrador_id)
    assert "Sin diagnóstico de IA" in draft.justificacion
    assert "vibración 8.2 mm/s" in draft.justificacion


def test_tope_diario_no_llama_a_la_ia_pero_crea_el_borrador(
    deps, plant_source, store, events, diagnoser, settings
):
    events.ai_today_extra = settings.alarma_max_eventos_ia_dia
    final = process_event(receive(deps, plant_source), deps)
    assert diagnoser.calls == 0
    assert final.estado == "borrador_creado" and not final.usa_ia
    assert "tope diario" in final.motivo


def test_si_el_diagnostico_falla_el_borrador_se_crea_igual(deps, plant_source, store):
    deps.diagnose = FakeDiagnoser(fail=True)
    final = process_event(receive(deps, plant_source), deps)
    assert final.estado == "borrador_creado"
    assert "falló el agente (RuntimeError)" in final.motivo


def test_base_borrada_deja_el_evento_en_error(deps, plant_source, source_repo):
    event = receive(deps, plant_source)
    source_repo.delete(plant_source.id)
    final = process_event(event, deps)
    assert final.estado == "error" and "ya no existe" in final.motivo


def test_error_inesperado_no_lanza(deps, plant_source, monkeypatch):
    def boom(*args, **kwargs):
        raise ValueError("x")

    monkeypatch.setattr(deps.drafts, "find_open", boom)
    final = process_event(receive(deps, plant_source), deps)
    assert final.estado == "error" and "ValueError" in final.motivo


# --------------------------------------------------------------- notificación saliente


def test_encola_la_notificacion_firmada(deps, plant_source, deliveries, settings, clock):
    settings.webhook_salida_url = "http://127.0.0.1:9000/"
    settings.webhook_secreto_salida = SecretStr(SALIDA)
    final = process_event(receive(deps, plant_source), deps)

    (delivery,) = deliveries.list()
    assert delivery.borrador_id == final.borrador_id
    assert delivery.payload["alarma"] == "E-214" and delivery.payload["prioridad"] == "critica"
    assert delivery.payload["url_bandeja"].endswith(f"/ordenes?borrador={final.borrador_id}")

    sender = ScriptedSender(200)
    process_due(deliveries, settings, clock, sender)
    url, body, headers = sender.calls[0]
    assert body == body_for(delivery)
    signing.verify(SALIDA, headers[signing.SIGNATURE_HEADER], body, now=clock().timestamp())
    assert deliveries.get(delivery.id).estado == "entregada"


def test_sin_url_de_salida_no_encola(deps, plant_source, deliveries):
    process_event(receive(deps, plant_source), deps)
    assert deliveries.items == {}


def test_agrupado_no_notifica_otra_vez(deps, plant_source, deliveries, settings):
    settings.webhook_salida_url = "http://127.0.0.1:9000/"
    settings.webhook_secreto_salida = SecretStr(SALIDA)
    process_event(receive(deps, plant_source, "evento-0001"), deps)
    process_event(receive(deps, plant_source, "evento-0002"), deps)
    assert len(deliveries.items) == 1


# --------------------------------------------------------------- agente real con Claude falso


def test_el_agente_automatico_no_tiene_la_herramienta_de_ordenes(
    settings, agent_llm, store, embedder, reranker, plant_source, events
):
    agent_llm.messages.script = [reply(text("La E-214 indica desgaste del rodamiento."))]
    diagnose = agent_diagnoser(
        settings, agent_llm, lambda: store, lambda: embedder, lambda: reranker
    )
    deps_events = events
    deps_events.insert_if_new(
        AlarmEvent(
            evento_id="scada-0001",
            equipo_codigo="EX-03",
            codigo_alarma="E-214",
            ocurrio_en=datetime.now(UTC),
            severidad="alta",
            lecturas={"vibracion_mm_s": 8.2},
        ),
        "hash",
        plant_source.id,
        None,
    )
    event = deps_events.claim_next()
    from app.integrations.plant import lookup_alarm

    path = settings.data_dir / plant_source.ruta_archivo
    ctx = lookup_alarm(path, "EX-03", "E-214")
    linked = []
    diagnosis = diagnose(event, ctx, plant_source, path, linked.append)

    call = agent_llm.messages.calls[0]
    names = [t["name"] for t in call["tools"]]
    assert "crear_borrador_orden" not in names
    assert names == [t.name for t in AUTO_TOOLS]
    question = call["messages"][-1]["content"][-1]["text"]
    assert question == build_question(event, ctx, settings.planta_zona_horaria)
    assert "E-214" in question and "EX-03" in question and "vibración 8.2 mm/s" in question
    assert diagnosis.texto == "La E-214 indica desgaste del rodamiento."
    assert diagnosis.costo_usd > 0
    assert linked == [diagnosis.conversacion_id]
    assert store.closed == 1  # la conexión del agente se cierra al terminar


def test_presupuesto_por_evento(settings, agent_llm, store, embedder, reranker, plant_source):
    """Con un presupuesto mínimo, el agente se detiene después de la primera llamada."""
    settings.alarma_presupuesto_usd = 0.000001
    agent_llm.messages.script = [
        reply({"type": "tool_use", "id": "t1", "name": "describir_historial", "input": {}}),
        reply(text("no debería llegar aquí")),
    ]
    diagnose = agent_diagnoser(
        settings, agent_llm, lambda: store, lambda: embedder, lambda: reranker
    )
    from app.integrations.events import StoredEvent
    from app.integrations.plant import lookup_alarm

    path = settings.data_dir / plant_source.ruta_archivo
    event = StoredEvent(
        id=uuid4(),
        evento_id="scada-0002",
        cuerpo_sha256="h",
        equipo_codigo="EX-03",
        codigo_alarma="E-214",
        severidad="alta",
        ocurrio_en=datetime.now(UTC),
        lecturas={},
        fuente_id=plant_source.id,
        estado="procesando",
        motivo=None,
        usa_ia=False,
        borrador_id=None,
        conversacion_id=None,
        costo_usd=0,
        trace_id=None,
        recibido_en=datetime.now(UTC),
        procesado_en=None,
    )
    diagnosis = diagnose(event, lookup_alarm(path, "EX-03", "E-214"), plant_source, path, print)
    assert len(agent_llm.messages.calls) == 1
    assert diagnosis.stop_reason == "presupuesto"
