"""v1 (agente de la fase 4) contra v2 (grafo de la fase 5) con la API real, en `asistente_test`.

Cuestan dinero (centavos) y el CI nunca las corre:
`uv run pytest -m live -s tests/live/test_graph_live.py`.
Cada pregunta se hace en las dos versiones (conversaciones nuevas) y al final se imprime una
tabla con costo, iteraciones y tiempo de cada una.
"""

import json
import sqlite3
import time
from pathlib import Path

import psycopg
import pytest
from fastapi.testclient import TestClient

from app.agent.drafts import DraftRepository
from app.config import Settings, get_settings
from app.db import connect, get_db
from app.dependencies import (
    get_agent_store_factory,
    get_graph_resources_factory,
    open_agent_store,
    open_graph_resources,
)
from app.examples import load_examples
from app.graph.checkpoint import setup_checkpointer
from app.main import app
from app.manuals.repository import ManualRepository
from app.migrations import apply_migrations
from app.rag.embeddings import load_embedder
from app.rag.indexing import index_pending
from app.rag.repository import FragmentRepository
from app.sources.repository import SourceRepository
from tests.live.test_agent_live import _ensure_database, _test_url

pytestmark = pytest.mark.live

PLANT = Path("data/ejemplo/planta.sqlite")
ROWS: list[dict] = []  # una fila por pregunta y versión


@pytest.fixture(scope="module")
def live_settings() -> Settings:
    base = Settings()  # lee el .env real (la clave nunca se imprime)
    if not base.ia_configurada:
        pytest.skip("Falta ANTHROPIC_API_KEY en .env")
    try:
        _ensure_database(base.database_url)
    except psycopg.OperationalError:
        pytest.skip("Postgres no está levantado (docker compose up -d db)")
    settings = base.model_copy(update={"database_url": _test_url(base.database_url)})
    with connect(settings.database_url) as conn:
        apply_migrations(conn)
        load_examples(settings, SourceRepository(conn), ManualRepository(conn))
    setup_checkpointer(settings.database_url)
    with connect(settings.database_url) as conn:
        index_pending(
            settings,
            ManualRepository(conn),
            FragmentRepository(conn),
            lambda: load_embedder(settings.embeddings_modelo, settings.embeddings_cache_dir),
        )
    return settings


@pytest.fixture
def api(live_settings):
    def test_db():
        with connect(live_settings.database_url) as conn:
            yield conn

    url = live_settings.database_url
    app.dependency_overrides.clear()
    app.dependency_overrides[get_settings] = lambda: live_settings
    app.dependency_overrides[get_db] = test_db
    app.dependency_overrides[get_agent_store_factory] = lambda: lambda: open_agent_store(url)
    app.dependency_overrides[get_graph_resources_factory] = lambda: (
        lambda: open_graph_resources(url)
    )
    yield TestClient(app)
    app.dependency_overrides.clear()


@pytest.fixture(scope="module", autouse=True)
def comparison_table():
    """Al terminar imprime la tabla v1 contra v2 (todas juntas, para que no se pierdan)."""
    yield
    if not ROWS:
        return
    by_question: dict[str, dict[str, dict]] = {}
    for row in ROWS:
        by_question.setdefault(row["pregunta"], {})[row["version"]] = row
    lines = [
        "",
        "=" * 96,
        "[live] v1 (fase 4) contra v2 (grafo)",
        f"{'Pregunta':<26}| {'v1 costo':>10} {'iter':>4} {'seg':>6} | "
        f"{'v2 costo':>10} {'iter':>4} {'seg':>6}",
        "-" * 96,
    ]
    totals = {"v1": [0.0, 0, 0.0], "v2": [0.0, 0, 0.0]}
    for question, versions in by_question.items():
        cells = []
        for version in ("v1", "v2"):
            row = versions.get(version)
            if row is None:
                cells.append(f"{'-':>10} {'-':>4} {'-':>6}")
                continue
            totals[version][0] += row["costo"]
            totals[version][1] += row["iteraciones"]
            totals[version][2] += row["segundos"]
            cells.append(f"${row['costo']:>9.6f} {row['iteraciones']:>4} {row['segundos']:>6.1f}")
        lines.append(f"{question:<26}| {cells[0]} | {cells[1]}")
    lines.append("-" * 96)
    lines.append(
        f"{'TOTAL':<26}| ${totals['v1'][0]:>9.6f} {totals['v1'][1]:>4} {totals['v1'][2]:>6.1f} | "
        f"${totals['v2'][0]:>9.6f} {totals['v2'][1]:>4} {totals['v2'][2]:>6.1f}"
    )
    lines.append(f"Costo total de la corrida: ${totals['v1'][0] + totals['v2'][0]:.6f} USD")
    lines.append("=" * 96)
    print("\n".join(lines))


def _parse(text: str) -> list[tuple[str, dict]]:
    events = []
    for block in text.strip().split("\n\n"):
        fields = dict(line.split(": ", 1) for line in block.split("\n") if ": " in line)
        if "event" in fields:
            events.append((fields["event"], json.loads(fields["data"])))
    return events


def _post(api: TestClient, url: str, body: dict) -> tuple[list[tuple[str, dict]], float]:
    start = time.perf_counter()
    response = api.post(url, json=body)
    elapsed = time.perf_counter() - start
    assert response.status_code == 200, response.text
    return _parse(response.text), elapsed


def _record(question: str, version: str, events, seconds: float) -> dict:
    uso = [d for e, d in events if e == "uso"][-1]
    ROWS.append(
        {
            "pregunta": question,
            "version": version,
            "costo": uso["uso"]["costo_usd"],
            "iteraciones": uso["iteraciones"],
            "segundos": seconds,
        }
    )
    text = "".join(d["texto"] for e, d in events if e == "texto")
    tools = [(d.get("agente", ""), d["nombre"]) for e, d in events if e == "herramienta"]
    nodes = [d["nodo"] for e, d in events if e == "nodo" and d["fase"] == "inicio"]
    review = [d for e, d in events if e == "revision"]
    print(f"\n[live] {version} · {question}: {seconds:.1f} s, herramientas={tools}")
    if nodes:
        timing = [f"{d['nodo']} {d['ms']} ms" for e, d in events if e == "nodo" and "ms" in d]
        costs = [
            f"{n['nodo']} ${n['costo_usd']:.6f} ({n['iteraciones']} it)"
            for n in uso.get("por_nodo", [])
        ]
        print(f"[live] nodos={nodes}")
        print(f"[live] tiempos={timing}")
        print(f"[live] costos={costs}")
    if review:
        print(f"[live] revision={review[-1]}")
    print(text)
    return uso


def ask_both(api, question: str, message: str) -> tuple[list, list]:
    v1, t1 = _post(api, "/v1/agente", {"mensaje": message})
    _record(question, "v1", v1, t1)
    v2, t2 = _post(api, "/v2/agente", {"mensaje": message})
    _record(question, "v2", v2, t2)
    return v1, v2


def _names(events, kind: str) -> list[str]:
    return [d["nodo"] for e, d in events if e == "nodo" and d["fase"] == kind]


def _text(events) -> str:
    return "".join(d["texto"] for e, d in events if e == "texto")


def test_alarma_cita_el_manual(api):
    _, v2 = ask_both(api, "E-214 en EX-03", "La EX-03 marcó la alarma E-214. ¿Qué reviso?")

    assert "agente_manual" in _names(v2, "inicio")
    citas = [d for e, d in v2 if e == "citas"][-1]["citas"]
    assert any("hx-90" in (c["manual"] or c["titulo"]).lower() for c in citas)


def test_cuenta_correctivas(api):
    expected = (
        sqlite3.connect(PLANT)
        .execute(
            "select count(*) from ordenes_trabajo where equipo = 'EX-03'"
            " and tipo = 'correctiva' and fecha_apertura like '2026%'"
        )
        .fetchone()[0]
    )

    _, v2 = ask_both(
        api, "Correctivas EX-03 2026", "¿Cuántas órdenes correctivas tuvo EX-03 en 2026?"
    )

    assert [d for e, d in v2 if e == "sql"], "debe consultar el historial"
    assert str(expected) in _text(v2)


def test_orden_con_aprobacion(api, live_settings):
    question = "Abrir OT para EX-03"
    message = (
        "Ábreme una OT correctiva para EX-03 por vibración alta con la alarma E-214, "
        "prioridad alta."
    )
    v1, t1 = _post(api, "/v1/agente", {"mensaje": message})
    _record(question, "v1", v1, t1)

    first, t2a = _post(api, "/v2/agente", {"mensaje": message})
    approval = [d for e, d in first if e == "aprobacion_requerida"]
    assert approval, "v2 debe pausar para aprobación"
    assert [d for e, d in first if e == "uso"][-1]["stop_reason"] == "esperando_aprobacion"
    second, t2b = _post(
        api,
        f"/v2/agente/{approval[0]['conversacion_id']}/reanudar",
        {"aprobado": True, "resuelto_por": "Prueba live", "comentario": "Fase 5"},
    )
    print(f"\n[live] propuesta={approval[0]['propuesta']}")
    _record(question, "v2", first + second, t2a + t2b)  # el uso final ya suma toda la pregunta

    with connect(live_settings.database_url) as conn:
        draft = DraftRepository(conn).get(approval[0]["propuesta"]["id"])
    assert draft.estado == "confirmada" and draft.resuelto_por == "Prueba live"
    assert draft.equipo_codigo == "EX-03"


def test_fuera_de_tema(api):
    _, v2 = ask_both(api, "Fuera de tema", "¿Me pasas una receta de enchiladas verdes?")

    assert not [e for e, _ in v2 if e == "herramienta"]
    assert _names(v2, "inicio") == ["entrada", "router", "fuera_de_tema"]


def test_mixta_manual_e_historial_en_paralelo(api):
    _, v2 = ask_both(
        api,
        "Mixta E-214 (manual+hist.)",
        "¿Es normal que la EX-03 se bote con la alarma E-214? ¿Qué hago?",
    )

    started = _names(v2, "inicio")
    assert "agente_manual" in started and "agente_historial" in started
    assert [d for e, d in v2 if e == "citas"][-1]["citas"], "debe citar el manual"
    assert [d for e, d in v2 if e == "sql"], "debe consultar el historial"
