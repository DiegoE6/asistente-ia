"""Bitácora, feedback y métricas contra el Postgres real (`uv run pytest -m integration`).

Las métricas y el feedback corren dentro de una transacción que se deshace al final. El hilo
de la bitácora usa su propia conexión con autocommit, así que esa prueba borra sus filas.
"""

from uuid import uuid4

import psycopg
import pytest

from app.config import Settings
from app.db import connect
from app.migrations import apply_migrations
from app.observability.bitacora import BitacoraWriter
from app.observability.metrics import ObservabilityRepository

pytestmark = pytest.mark.integration


@pytest.fixture(scope="module", autouse=True)
def migrated():
    try:
        with connect() as conn:
            apply_migrations(conn)
    except psycopg.OperationalError:
        pytest.skip("Postgres no está levantado (docker compose up -d db)")


@pytest.fixture
def conn():
    connection = connect()
    connection.execute("select 1")
    # Las métricas leen TODA la bitácora: se vacía dentro de la transacción (se deshace).
    connection.execute("delete from bitacora_llm")
    connection.execute("delete from feedback")
    yield connection
    connection.rollback()
    connection.close()


def add_call(conn, trace_id: str, **fields) -> None:
    row = {
        "trace_id": trace_id,
        "endpoint": "v1",
        "nodo": "agente",
        "modelo": "claude-haiku-5-5",
        "tokens_entrada": 1000,
        "tokens_salida": 100,
        "cache_lectura": 0,
        "costo_usd": 0.001,
        "latencia_ms": 1000,
        "iteracion": 1,
        "pregunta": None,
        "error": None,
        **fields,
    }
    columns = ", ".join(row)
    values = ", ".join(f"%({c})s" for c in row)
    conn.execute(f"insert into bitacora_llm ({columns}) values ({values})", row)


def test_metricas_por_pregunta(conn):
    a, b, c = (uuid4().hex for _ in range(3))
    add_call(conn, a, pregunta="¿cuántas fallas?", iteracion=1, latencia_ms=1000)
    add_call(conn, a, iteracion=2, latencia_ms=2000, cache_lectura=800)
    add_call(conn, a, iteracion=3, latencia_ms=1000, modelo="claude-sonnet-5-5", costo_usd=0.01)
    add_call(conn, b, endpoint="v2", nodo="router", latencia_ms=500)
    add_call(conn, c, error="APIStatusError: 529", latencia_ms=100, costo_usd=0)
    # Fuera del periodo: no cuenta.
    add_call(conn, uuid4().hex, creado_en="2020-01-01T00:00:00Z")
    conn.execute("insert into feedback (trace_id, valor, comentario) values (%s, -1, 'mal')", (a,))
    conn.execute("insert into feedback (trace_id, valor) values (%s, 1)", (b,))

    m = ObservabilityRepository(conn).metrics(7)

    r = m.resumen
    assert r.preguntas == 3 and r.llamadas == 5 and r.errores == 1
    assert r.costo_usd == pytest.approx(0.013)
    assert r.costo_por_pregunta_usd == pytest.approx(0.013 / 3, abs=1e-6)
    # Latencia por pregunta: a=4000, b=500, c=100 -> p50 = 500.
    assert r.latencia_p50_ms == 500
    assert r.cache_lectura_pct == pytest.approx(100 * 800 / 5000)
    assert m.mas_iteraciones[0].trace_id == a
    assert m.mas_iteraciones[0].iteraciones == 3
    assert m.mas_iteraciones[0].pregunta == "¿cuántas fallas?"
    assert {g.nombre: g.preguntas for g in m.por_endpoint} == {"v1": 2, "v2": 1}
    assert m.por_modelo[0].nombre == "claude-sonnet-5-5"  # el más caro primero
    assert len(m.por_dia) == 1 and m.por_dia[0].preguntas == 3
    assert m.feedback.positivos == 1 and m.feedback.negativos == 1
    [negative] = m.feedback.ultimos_negativos
    assert negative.comentario == "mal" and negative.pregunta == "¿cuántas fallas?"


def test_metricas_sin_datos(conn):
    m = ObservabilityRepository(conn).metrics(7)
    assert m.resumen.preguntas == 0 and m.resumen.costo_por_pregunta_usd == 0
    assert m.resumen.latencia_p50_ms is None and m.por_dia == []


def test_voto_upsert(conn):
    repo = ObservabilityRepository(conn)
    trace_id = uuid4().hex
    conversation_id = uuid4()
    first = repo.save_feedback(trace_id, conversation_id, 1, None)
    second = repo.save_feedback(trace_id, None, -1, "dato equivocado")
    assert second.valor == -1 and second.comentario == "dato equivocado"
    assert second.conversacion_id == conversation_id  # no se pierde al re-votar sin ella
    assert second.creado_en == first.creado_en
    count = conn.execute("select count(*) as n from feedback where trace_id = %s", (trace_id,))
    assert count.fetchone()["n"] == 1


def test_el_hilo_escribe_en_postgres():
    url = Settings(_env_file=None).database_url
    trace_id = uuid4().hex
    writer = BitacoraWriter()
    writer.enqueue(
        url,
        {
            "trace_id": trace_id,
            "conversacion_id": str(uuid4()),
            "endpoint": "v1",
            "nodo": "agente",
            "modelo": "claude-haiku-5-5",
            "costo_usd": 0.000123,
            "latencia_ms": 42,
            "pregunta": "prueba",
        },
    )
    assert writer.flush(timeout_s=10)
    with connect(url, autocommit=True) as conn:
        try:
            row = conn.execute(
                "select * from bitacora_llm where trace_id = %s", (trace_id,)
            ).fetchone()
            assert row is not None and row["latencia_ms"] == 42 and row["pregunta"] == "prueba"
        finally:
            conn.execute("delete from bitacora_llm where trace_id = %s", (trace_id,))
