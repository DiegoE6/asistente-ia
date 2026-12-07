"""Integraciones (migración 007) contra el Postgres real: eventos, anti-ruido, entregas, API keys,
rate limit y que el chat no liste los diagnósticos automáticos.

`uv run pytest -m integration`. Todo pasa dentro de una transacción que se deshace al final,
salvo el rate limit (usa su propia conexión) que borra su clave al terminar.
"""

from datetime import UTC, datetime, timedelta
from uuid import uuid4

import psycopg
import pytest

from app.agent.drafts import DraftRepository
from app.agent.memory import ConversationRepository
from app.config import get_settings
from app.db import connect
from app.integrations.api_keys import ApiKeyRepository, hash_key
from app.integrations.deliveries import DeliveryRepository
from app.integrations.events import AlarmEvent, EventRepository
from app.integrations.rate_limit import Limit, PostgresRateLimiter
from app.migrations import apply_migrations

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
    yield connection
    connection.rollback()
    connection.close()


def alarm(evento_id: str | None = None, **changes) -> AlarmEvent:
    fields = {
        "evento_id": evento_id or f"prueba-{uuid4().hex[:12]}",
        "equipo_codigo": "EX-03",
        "codigo_alarma": "E-214",
        "ocurrio_en": datetime.now(UTC),
        "severidad": "alta",
        "lecturas": {"vibracion_mm_s": 8.2},
    }
    fields.update(changes)
    return AlarmEvent(**fields)


def draft_fields(**changes) -> dict:
    fields = {
        "conversacion_id": None,
        "fuente_id": None,
        "equipo_codigo": f"ZZ-{uuid4().int % 900 + 100}",
        "equipo_verificado": True,
        "tipo": "correctiva",
        "descripcion": "Alarma de prueba",
        "prioridad": "alta",
        "codigo_alarma": "E-214",
        "justificacion": "prueba",
        "origen": "alarma_automatica",
    }
    fields.update(changes)
    return fields


def test_evento_idempotente_y_cola(conn):
    events = EventRepository(conn)
    event = alarm()
    first, created = events.insert_if_new(event, "h1", None, "trace")
    again, created_again = events.insert_if_new(event, "h1", None, "trace")
    assert created and not created_again and again.id == first.id
    assert first.lecturas == {"vibracion_mm_s": 8.2}

    claimed = events.claim_next()
    while claimed is not None and claimed.id != first.id:  # puede haber otros en la base
        claimed = events.claim_next()
    assert claimed.estado == "procesando"
    final = events.finish(first.id, "sin_accion", motivo="prueba", usa_ia=True, costo_usd=0.002)
    assert final.estado == "sin_accion" and final.costo_usd == pytest.approx(0.002)
    assert events.count_ai_today("America/Monterrey") >= 1


def test_estado_invalido_lo_rechaza_la_base(conn):
    events = EventRepository(conn)
    stored, _ = events.insert_if_new(alarm(), "h", None, None)
    with pytest.raises(psycopg.errors.CheckViolation), conn.transaction():
        events.finish(stored.id, "inventado")


def test_antiruido_y_datos_del_evento_en_el_borrador(conn):
    drafts = DraftRepository(conn)
    events = EventRepository(conn)
    stored, _ = events.insert_if_new(alarm(), "h", None, None)
    fields = draft_fields(evento_id=stored.id)
    first, created = drafts.create_unless_open(4, **fields)
    second, created_again = drafts.create_unless_open(4, **fields)
    assert created and not created_again and second.id == first.id
    events.finish(stored.id, "borrador_creado", borrador_id=first.id)

    loaded = drafts.get(first.id)
    assert loaded.origen == "alarma_automatica"
    assert loaded.alarma.lecturas == {"vibracion_mm_s": 8.2}
    assert loaded.alarma.eventos == 1
    drafts.resolve(first.id, "descartada", "Ana")
    _, created_after = drafts.create_unless_open(4, **fields)
    assert created_after  # resuelto: ya no agrupa


def test_entregas_intentos_y_reintento(conn):
    drafts = DraftRepository(conn)
    deliveries = DeliveryRepository(conn)
    draft = drafts.create(**draft_fields())
    now = datetime.now(UTC)
    delivery = deliveries.enqueue(
        borrador_id=draft.id,
        evento_id=None,
        url="http://127.0.0.1:9000/",
        formato="json",
        payload={"a": 1},
        max_intentos=5,
    )
    assert delivery.id in {d.id for d in deliveries.due(now + timedelta(seconds=1), 500)}
    deliveries.record_attempt(
        delivery.id,
        intento=1,
        codigo=None,
        error="Connection refused",
        latencia_ms=3,
        estado="fallida",
        proximo_intento_en=now,
        now=now,
    )
    assert deliveries.get(delivery.id).estado == "fallida"
    assert [a.error for a in deliveries.attempts(delivery.id)] == ["Connection refused"]
    retried = deliveries.retry(delivery.id, now)
    assert retried.estado == "pendiente" and retried.intentos == 0
    assert deliveries.retry(delivery.id, now) is None  # ya no está fallida


def test_api_keys_solo_hash(conn):
    repo = ApiKeyRepository(conn)
    created, key = repo.create("prueba", ["lectura", "webhooks"])
    row = conn.execute("select hash from api_keys where id = %s", (created.id,)).fetchone()
    assert row["hash"] == hash_key(key) and key not in row["hash"]
    assert repo.find(key).permisos == ["lectura", "webhooks"]
    repo.touch(created.id)
    assert repo.find(key).ultimo_uso_en is not None
    assert repo.revoke(created.prefijo).revocada_en is not None
    with pytest.raises(psycopg.errors.CheckViolation), conn.transaction():
        repo.create("mala", ["superusuario"])


def test_conversacion_automatica_no_sale_en_el_chat(conn):
    conversations = ConversationRepository(conn)
    events = EventRepository(conn)
    auto = conversations.create(None, "agente_v1")
    conversations.append(auto.id, "user", [{"type": "text", "text": "alarma"}])
    manual = conversations.create(None, "agente_v1")
    conversations.append(manual.id, "user", [{"type": "text", "text": "pregunta"}])
    stored, _ = events.insert_if_new(alarm(), "h", None, None)
    events.set_conversation(stored.id, auto.id)
    ids = {row["id"] for row in conversations.summaries(500, 0)}
    assert manual.id in ids and auto.id not in ids


def test_rate_limit_gcra_en_postgres():
    limiter = PostgresRateLimiter(get_settings().database_url)
    clave = f"prueba:{uuid4().hex}"
    limit = Limit(por_minuto=10, rafaga=2)
    now = datetime.now(UTC)
    try:
        results = [limiter.check(clave, limit, now) for _ in range(3)]
        assert [r.permitido for r in results] == [True, True, False]
        assert results[2].retry_after_s == 6
        assert limiter.check(clave, limit, now + timedelta(seconds=6)).permitido
    finally:
        with connect(autocommit=True) as conn:
            conn.execute("delete from limites_tasa where clave = %s", (clave,))


def test_rate_limit_sin_postgres_deja_pasar():
    limiter = PostgresRateLimiter("postgresql://nadie:nada@127.0.0.1:1/nada")
    assert limiter.check("x", Limit(1, 1), datetime.now(UTC)).permitido
