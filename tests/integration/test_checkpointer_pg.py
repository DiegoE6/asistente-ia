"""El checkpointer de LangGraph contra el Postgres real, en la base `asistente_test`.

No se usa una transacción revertida: el checkpointer necesita autocommit. Por eso corre en
la base de pruebas (no en la de desarrollo) y al final borra sus hilos con `delete_thread`.
Claude sigue siendo el falso con guion: aquí lo que se prueba es pausar en una conexión y
reanudar en otra, como pasa entre dos peticiones HTTP.

`uv run pytest -m integration`
"""

import json
from datetime import UTC, datetime
from pathlib import Path
from uuid import uuid4

import psycopg
import pytest
from langgraph.checkpoint.postgres import PostgresSaver
from langgraph.types import Command
from psycopg import sql
from psycopg.conninfo import conninfo_to_dict, make_conninfo

from app.agent.tool_loop import Budget
from app.config import Settings
from app.dependencies import open_graph_resources
from app.graph.checkpoint import connect_checkpointer, setup_checkpointer
from app.graph.deps import GraphDeps
from app.graph.stream import GraphResources, GraphRun, pending_interrupt, run_graph
from app.sources.repository import Source
from tests.fake_agent import FakeStore, reply, text, tool
from tests.fake_graph import FakeGraphClient, route
from tests.fake_rag import FakeEmbedder, FakeReranker
from tests.test_chat import parse_sse

pytestmark = pytest.mark.integration

TEST_DB = "asistente_test"


@pytest.fixture(scope="module")
def test_url() -> str:
    base = Settings(_env_file=None).database_url
    params = conninfo_to_dict(base)
    params["dbname"] = TEST_DB
    try:
        with psycopg.connect(base, autocommit=True, connect_timeout=5) as conn:
            if not conn.execute(
                "select 1 from pg_database where datname = %s", (TEST_DB,)
            ).fetchone():
                conn.execute(sql.SQL("create database {}").format(sql.Identifier(TEST_DB)))
    except psycopg.OperationalError:
        pytest.skip("Postgres no está levantado (docker compose up -d db)")
    url = make_conninfo(**params)
    setup_checkpointer(url)
    return url


@pytest.fixture
def thread_ids(test_url):
    ids: list[str] = []
    yield ids
    with connect_checkpointer(test_url) as conn:
        for thread_id in ids:
            PostgresSaver(conn).delete_thread(thread_id)


def test_tablas_del_checkpointer(test_url):
    with connect_checkpointer(test_url) as conn:
        tables = {
            row["tablename"]
            for row in conn.execute("select tablename from pg_tables where schemaname = 'public'")
        }
    assert {"checkpoints", "checkpoint_blobs", "checkpoint_writes", "checkpoint_migrations"} <= (
        tables
    )


def _run(test_url, store, llm, conversation_id, graph_input, example_plant):
    conn = connect_checkpointer(test_url)
    resources = GraphResources(
        store=store,
        checkpointer=PostgresSaver(conn),
        try_lock=lambda _id: True,
        close=conn.close,
    )
    settings = Settings(_env_file=None, anthropic_api_key="sk-ant-prueba")
    source = Source(
        id=uuid4(),
        nombre="Planta de ejemplo",
        tipo="ejemplo",
        formato_original="sqlite",
        ruta_archivo="ejemplo/planta.sqlite",
        tamano_bytes=1,
        num_tablas=6,
        creado_en=datetime.now(UTC),
    )
    deps = GraphDeps(
        client=llm,
        settings=settings,
        model=settings.anthropic_model,
        store=store,
        source=source,
        source_path=Path(example_plant),
        conversation_id=conversation_id,
        load_embedder=FakeEmbedder,
        load_reranker=FakeReranker,
        budget=Budget(settings.grafo_presupuesto_usd),
    )
    body = "".join(
        f"event: {e.event}\ndata: {json.dumps(e.data)}\n\n"
        for e in run_graph(GraphRun(resources, deps, graph_input, user_text=None))
    )
    return parse_sse(body)


def test_pausa_en_una_conexion_y_reanuda_en_otra(test_url, thread_ids, example_plant):
    store = FakeStore(fragments=None)
    conversation = store.conversations.create(None, "multiagente_v1")
    thread_ids.append(str(conversation.id))
    llm = FakeGraphClient()
    llm.script(
        router=[route("orden", equipo="EX-03")],
        sintesis=[reply(text("Prepararé la orden."))],
        ordenes=[
            reply(
                tool(
                    "proponer_orden",
                    {
                        "equipo_codigo": "EX-03",
                        "tipo": "correctiva",
                        "descripcion": "Revisar rodamiento",
                        "prioridad": "alta",
                        "justificacion": "Pedido del técnico",
                    },
                )
            ),
            reply(text("Pendiente de aprobación.")),
        ],
    )

    first = _run(
        test_url,
        store,
        llm,
        conversation.id,
        {"mensaje": "abre una orden para EX-03"},
        example_plant,
    )
    assert any(name == "aprobacion_requerida" for name, _ in first)

    # Conexión nueva, checkpointer nuevo: el estado viene de Postgres.
    with connect_checkpointer(test_url) as conn:
        from app.graph.stream import compile_graph, thread_config

        snapshot = compile_graph(PostgresSaver(conn)).get_state(thread_config(conversation.id))
        assert pending_interrupt(snapshot)["propuesta"]["equipo_codigo"] == "EX-03"

    second = _run(
        test_url,
        store,
        llm,
        conversation.id,
        Command(resume={"aprobado": True, "resuelto_por": "Ana", "comentario": None}),
        example_plant,
    )
    (draft,) = store.drafts.items.values()
    assert draft.estado == "confirmada"
    assert [d for n, d in second if n == "uso"][-1]["stop_reason"] == "end_turn"


def test_advisory_lock_por_conversacion(test_url):
    conversation_id = uuid4()
    first = open_graph_resources(test_url)
    second = open_graph_resources(test_url)
    try:
        assert first.try_lock(conversation_id) is True
        assert second.try_lock(conversation_id) is False  # la otra petición espera su turno
    finally:
        first.close()  # cerrar la conexión libera el candado
    try:
        third = open_graph_resources(test_url)
        assert third.try_lock(conversation_id) is True
        third.close()
    finally:
        second.close()


def _age(test_url, thread_id: str) -> None:
    """Hace que todos los checkpoints del hilo parezcan de 2020."""
    with connect_checkpointer(test_url) as conn:
        conn.execute(
            "update checkpoints set checkpoint = jsonb_set(checkpoint, '{ts}',"
            " '\"2020-01-01T00:00:00+00:00\"') where thread_id = %s",
            (thread_id,),
        )


def test_retencion_respeta_aprobaciones_pendientes(test_url, thread_ids, example_plant):
    from scripts.retencion import purge_checkpoints

    store = FakeStore(fragments=None)
    llm = FakeGraphClient()
    finished = store.conversations.create(None, "multiagente_v1")
    pending = store.conversations.create(None, "multiagente_v1")
    thread_ids.extend([str(finished.id), str(pending.id)])
    llm.script(router=[route()], sintesis=[reply(text("Hola."))])
    _run(test_url, store, llm, finished.id, {"mensaje": "hola"}, example_plant)
    llm.script(
        router=[route("orden", equipo="EX-03")],
        sintesis=[reply(text("Prepararé la orden."))],
        ordenes=[
            reply(
                tool(
                    "proponer_orden",
                    {
                        "equipo_codigo": "EX-03",
                        "tipo": "correctiva",
                        "descripcion": "Revisar rodamiento",
                        "prioridad": "alta",
                        "justificacion": "Pedido del técnico",
                    },
                )
            ),
            reply(text("Pendiente de aprobación.")),
        ],
    )
    events = _run(
        test_url, store, llm, pending.id, {"mensaje": "abre una orden para EX-03"}, example_plant
    )
    assert any(name == "aprobacion_requerida" for name, _ in events)
    _age(test_url, str(finished.id))
    _age(test_url, str(pending.id))

    # Simular no borra nada.
    purged, kept = purge_checkpoints(test_url, 30, simulate=True)
    assert purged >= 1 and kept >= 1
    purge_checkpoints(test_url, 30, simulate=False)

    with connect_checkpointer(test_url) as conn:
        left = {
            row["thread_id"]
            for row in conn.execute(
                "select distinct thread_id from checkpoints where thread_id = any(%s)",
                ([str(finished.id), str(pending.id)],),
            )
        }
    assert left == {str(pending.id)}  # la orden pendiente se puede seguir aprobando
