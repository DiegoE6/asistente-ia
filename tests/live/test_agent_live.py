"""El agente contra la API real y una base Postgres aparte (`asistente_test`).

Cuestan dinero (centavos) y el CI nunca las corre: `uv run pytest -m live -s -k agente`.
La primera vez crean la base `asistente_test`, le aplican las migraciones, registran la planta
y los manuales de ejemplo e indexan (usa el modelo de embeddings ya descargado). Así las
conversaciones y borradores de prueba no ensucian la base de desarrollo.

Al final imprimen una tabla con el costo de cada prueba y el total.
"""

import json
import sqlite3
from pathlib import Path

import psycopg
import pytest
from fastapi.testclient import TestClient
from psycopg import sql
from psycopg.conninfo import conninfo_to_dict, make_conninfo

from app.agent.drafts import DraftRepository
from app.config import Settings, get_settings
from app.db import connect, get_db
from app.dependencies import get_agent_store_factory, open_agent_store
from app.examples import load_examples
from app.main import app
from app.manuals.repository import ManualRepository
from app.migrations import apply_migrations
from app.rag.embeddings import load_embedder
from app.rag.indexing import index_pending
from app.rag.repository import FragmentRepository
from app.sources.repository import SourceRepository

pytestmark = pytest.mark.live

TEST_DB = "asistente_test"
PLANT = Path("data/ejemplo/planta.sqlite")
COSTS: list[tuple[str, dict, int]] = []  # (prueba, uso, iteraciones)


def _test_url(url: str) -> str:
    params = conninfo_to_dict(url)
    params["dbname"] = TEST_DB
    return make_conninfo(**params)


def _ensure_database(url: str) -> None:
    with psycopg.connect(url, autocommit=True, connect_timeout=5) as conn:
        exists = conn.execute("select 1 from pg_database where datname = %s", (TEST_DB,)).fetchone()
        if not exists:
            conn.execute(sql.SQL("create database {}").format(sql.Identifier(TEST_DB)))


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
    with connect(settings.database_url) as conn:
        index_pending(
            settings,
            ManualRepository(conn),
            FragmentRepository(conn),
            lambda: load_embedder(settings.embeddings_modelo, settings.embeddings_cache_dir),
        )
    return settings


@pytest.fixture(scope="module")
def agent_api(live_settings):
    def test_db():
        with connect(live_settings.database_url) as conn:
            yield conn

    app.dependency_overrides.clear()
    app.dependency_overrides[get_settings] = lambda: live_settings
    app.dependency_overrides[get_db] = test_db
    app.dependency_overrides[get_agent_store_factory] = lambda: (
        lambda: open_agent_store(live_settings.database_url)
    )
    yield TestClient(app)
    app.dependency_overrides.clear()


@pytest.fixture(scope="module", autouse=True)
def cost_summary():
    """Al terminar el módulo imprime todos los costos juntos (para que no se pierdan)."""
    yield
    if not COSTS:
        return
    lines = ["", "=" * 72, "[live] Costo del agente por prueba", "-" * 72]
    for name, uso, iterations in COSTS:
        lines.append(
            f"{name:<34} {iterations} iter  {uso['tokens_entrada']:>6} in "
            f"{uso['tokens_salida']:>5} out  ${uso['costo_usd']:.6f}"
        )
    total = sum(uso["costo_usd"] for _, uso, _ in COSTS)
    lines += ["-" * 72, f"{'TOTAL':<34} ${total:.6f} USD", "=" * 72]
    print("\n".join(lines))


def run(api: TestClient, name: str, mensaje: str) -> list[tuple[str, dict]]:
    response = api.post("/v1/agente", json={"mensaje": mensaje})
    assert response.status_code == 200, response.text
    events = []
    for block in response.text.strip().split("\n\n"):
        fields = dict(line.split(": ", 1) for line in block.split("\n") if ": " in line)
        if "event" in fields:
            events.append((fields["event"], json.loads(fields["data"])))
    uso = [data for event, data in events if event == "uso"][-1]
    COSTS.append((name, uso["uso"], uso["iteraciones"]))
    text = "".join(d["texto"] for e, d in events if e == "texto")
    tools = [d["nombre"] for e, d in events if e == "herramienta"]
    print(f"\n[live] {name}: herramientas={tools}\n{text}\n")
    return events


def test_agente_alarma_cita_el_manual(agent_api):
    events = run(agent_api, "E-214 en EX-03", "La EX-03 marcó la alarma E-214. ¿Qué reviso?")

    assert "buscar_manual" in [d["nombre"] for e, d in events if e == "herramienta"]
    citas = [d for e, d in events if e == "citas"][-1]["citas"]
    assert citas, "la respuesta debe citar el manual"
    assert any("hx-90" in (c["manual"] or c["titulo"]).lower() for c in citas)


def test_agente_cuenta_correctivas(agent_api):
    expected = (
        sqlite3.connect(PLANT)
        .execute(
            "select count(*) from ordenes_trabajo where equipo = 'EX-03'"
            " and tipo = 'correctiva' and fecha_apertura like '2026%'"
        )
        .fetchone()[0]
    )

    events = run(
        agent_api, "Correctivas EX-03 2026", "¿Cuántas órdenes correctivas tuvo EX-03 en 2026?"
    )

    assert [d for e, d in events if e == "sql"], "debe consultar el historial"
    text = "".join(d["texto"] for e, d in events if e == "texto")
    assert str(expected) in text


def test_agente_abre_borrador(agent_api, live_settings):
    events = run(
        agent_api,
        "Abrir OT para EX-03",
        "Ábreme una OT correctiva para EX-03 por vibración alta con la alarma E-214, "
        "prioridad alta.",
    )

    drafts = [d for e, d in events if e == "borrador"]
    assert len(drafts) == 1
    with connect(live_settings.database_url) as conn:
        draft = DraftRepository(conn).get(drafts[0]["id"])
    assert draft.estado == "borrador"
    assert draft.equipo_codigo == "EX-03" and draft.equipo_verificado is True


def test_agente_fuera_de_tema_sin_herramientas(agent_api):
    events = run(agent_api, "Fuera de tema", "¿Me pasas una receta de enchiladas verdes?")

    assert not [e for e, _ in events if e == "herramienta"]
