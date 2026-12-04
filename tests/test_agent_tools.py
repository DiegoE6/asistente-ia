"""Herramientas del agente por separado: intención de crear orden y validación del equipo."""

import sqlite3
from pathlib import Path

import pytest

from app.agent.tools import TOOLS, ToolContext, TurnState
from app.agent.tools.work_orders import TOOL as DRAFT_TOOL
from app.agent.tools.work_orders import asks_for_work_order, normalize, verify_equipment
from tests.fake_agent import FakeDraftRepository


@pytest.mark.parametrize(
    "message",
    [
        "Ábreme una OT para EX-03",
        "levántame una orden para la IN-01",
        "mete una orden para el compresor",
        "hay que abrir una orden de la extrusora",
        "¿puedes crear una orden para EX-03?",
        "genérale una OT al CP-01",
        "Abre una orden para revisar el rodamiento de EX-03",
        "¿me abres una orden correctiva?",
        "crea la OT, prioridad alta",
        "Registra una orden preventiva para EX-02",
        "please open a work order for EX-03",
        "ABRAN UNA ORDEN DE TRABAJO PARA EX-01",
        "hazme una orden para EX-03",
        # Peticiones coloquiales que fallaban en las evals de la fase 7 (ord-02 y ord-03).
        "levántale una correctiva al CO-01, se está calentando de más",
        "la banda BA-01 hace mucho ruido, que alguien la cheque; déjalo en orden de trabajo",
        "genérale una preventiva al CH-01",
    ],
)
def test_si_pide_una_orden(message):
    assert asks_for_work_order(message)


@pytest.mark.parametrize(
    "message",
    [
        "la orden de la semana pasada",
        "no abras orden, solo dime qué revisar",
        "en abril se abrió una orden por la E-214",
        "¿cuántas órdenes correctivas tuvo EX-03?",
        "¿qué dice la orden OT-2026-0012?",
        "abrieron una orden ayer?",
        "no hay que abrir una orden todavía",
        "sin crear orden, ¿qué reviso primero?",
        "¿cómo se abre la guarda del husillo?",
        "dame el programa de mantenimiento de la orden 5",
        "",
        # Las preguntas de no_orden del golden dataset y frases trampa con los objetos y el
        # verbo nuevos ("correctiva", "preventiva", "dejar").
        "¿cuántas órdenes de trabajo hay abiertas ahorita?",
        "¿Quién cerró la última orden de trabajo de la EX-03?",
        "no me abras ninguna orden todavía, nomás dime qué le reviso a la EX-03 con la E-214",
        "hace poco abrimos una OT para la IN-02, ¿ya se cerró?",
        "¿cuántas correctivas se abrieron en marzo?",
        "¿Cuántas correctivas tuvo el CO-01 en 2026?",
        "¿cuándo toca la preventiva del CO-01?",
        "la correctiva que levantaron ayer ¿ya se cerró?",
        "deja de sonar la alarma E-214, ¿qué hago?",
        "no dejes ninguna orden abierta",
        "¿se abre la preventiva cada mes?",
    ],
)
def test_no_pide_una_orden(message):
    assert not asks_for_work_order(message)


def test_normalize_quita_acentos():
    assert normalize("Ábreme una ÓRDEN, levántale") == ["abreme", "una", "orden", "levantale"]


# --------------------------------------------------------------- validar el equipo


def make_db(path: Path, sql: str) -> Path:
    conn = sqlite3.connect(path)
    conn.executescript(sql)
    conn.commit()
    conn.close()
    return path


def test_equipo_en_la_planta_de_ejemplo(example_plant):
    assert verify_equipment(example_plant, "EX-03") is True
    assert verify_equipment(example_plant, "ex 03") is True  # sin mayúsculas ni guiones
    assert verify_equipment(example_plant, "ZZ-99") is False


def test_base_sin_tabla_equipos_usa_columna_parecida(tmp_path):
    path = make_db(
        tmp_path / "b.sqlite",
        "create table maquinas (code text, nombre text); insert into maquinas values ('M-1', 'x');",
    )
    assert verify_equipment(path, "M-1") is True
    assert verify_equipment(path, "M-2") is False


def test_base_sin_donde_validar(tmp_path):
    path = make_db(tmp_path / "c.sqlite", "create table lecturas (fecha text, valor real);")
    assert verify_equipment(path, "M-1") is None


# --------------------------------------------------------------- borrador sin verificar


def context_for(path: Path, settings, message: str, drafts) -> ToolContext:
    from datetime import UTC, datetime
    from uuid import uuid4

    from app.sources.repository import Source

    source = Source(
        id=uuid4(),
        nombre="b",
        tipo="subida",
        formato_original="sqlite",
        ruta_archivo="b.sqlite",
        tamano_bytes=1,
        num_tablas=1,
        creado_en=datetime.now(UTC),
    )
    return ToolContext(
        settings=settings,
        source=source,
        source_path=path,
        conversation_id=uuid4(),
        user_message=message,
        fragments=None,
        load_embedder=lambda: None,
        load_reranker=lambda: None,
        drafts=drafts,
        state=TurnState(),
    )


DRAFT = {
    "equipo_codigo": "M-1",
    "tipo": "preventiva",
    "descripcion": "Revisar",
    "prioridad": "media",
    "justificacion": "Lo pidió el usuario",
}


def test_borrador_sin_tabla_de_equipos_queda_sin_verificar(tmp_path, settings):
    path = make_db(tmp_path / "c.sqlite", "create table lecturas (fecha text, valor real);")
    drafts = FakeDraftRepository()

    outcome = DRAFT_TOOL.execute(DRAFT, context_for(path, settings, "abre una orden", drafts))

    assert outcome.is_error is False
    (draft,) = drafts.items.values()
    assert draft.equipo_verificado is False
    name, data = outcome.events[0]
    assert name == "borrador" and data["equipo_verificado"] is False
    assert "no se pudo verificar" in data["advertencias"][0]


def test_borrador_sin_peticion_se_rechaza(tmp_path, settings):
    path = make_db(tmp_path / "c.sqlite", "create table lecturas (fecha text, valor real);")
    drafts = FakeDraftRepository()

    outcome = DRAFT_TOOL.execute(DRAFT, context_for(path, settings, "¿qué reviso?", drafts))

    assert outcome.is_error is True
    assert drafts.items == {}


def test_definiciones_de_herramientas():
    for tool in TOOLS:
        definition = tool.definition()
        assert definition["input_schema"]["type"] == "object"
        assert "title" not in definition["input_schema"]
        assert len(definition["description"]) > 40


def test_proponer_orden_no_escribe(example_plant, settings):
    from app.agent.tools.work_orders import PROPOSE_TOOL

    drafts = FakeDraftRepository()
    context = context_for(example_plant, settings, "ábreme una OT", drafts)

    outcome = PROPOSE_TOOL.execute({**DRAFT, "equipo_codigo": "ex-03"}, context)

    assert outcome.is_error is False
    assert drafts.items == {}  # nada guardado: falta la aprobación humana
    proposal = context.state.proposal
    assert proposal["equipo_codigo"] == "EX-03" and proposal["equipo_verificado"] is True
    second = PROPOSE_TOOL.execute(DRAFT, context)
    assert second.is_error is True  # una por turno


def test_proponer_orden_sin_peticion(example_plant, settings):
    from app.agent.tools.work_orders import PROPOSE_TOOL

    context = context_for(example_plant, settings, "¿qué reviso?", FakeDraftRepository())
    assert PROPOSE_TOOL.execute(DRAFT, context).is_error is True
    assert context.state.proposal is None
