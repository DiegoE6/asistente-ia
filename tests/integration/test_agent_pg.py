"""Conversaciones, mensajes y borradores contra el Postgres real (migración 004).

Se corren a mano con la base levantada: `uv run pytest -m integration`. Todo pasa dentro de
una transacción que se deshace al final: no deja datos en la base de desarrollo.
"""

import psycopg
import pytest

from app.agent.drafts import DraftRepository
from app.agent.memory import ConversationRepository
from app.db import connect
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
    connection.execute("select 1")  # abre la transacción que se deshace al final
    yield connection
    connection.rollback()
    connection.close()


def test_mensajes_en_orden_con_jsonb(conn):
    repo = ConversationRepository(conn)
    conversation = repo.create(None, "agente_v1")

    first = repo.append(conversation.id, "user", [{"type": "text", "text": "¿EX-03?"}])
    second = repo.append(
        conversation.id,
        "assistant",
        [{"type": "tool_use", "id": "t1", "name": "x", "input": {"a": 1}}],
        {"costo_usd": 0.001},
    )

    assert (first, second) == (1, 2)
    messages = repo.messages(conversation.id)
    assert [m.rol for m in messages] == ["user", "assistant"]
    assert messages[1].contenido[0]["input"] == {"a": 1}
    assert messages[1].uso == {"costo_usd": 0.001}
    assert repo.get(conversation.id).prompt_version == "agente_v1"


def test_rol_invalido_lo_rechaza_la_base(conn):
    repo = ConversationRepository(conn)
    conversation = repo.create(None, "agente_v1")
    with pytest.raises(psycopg.errors.CheckViolation), conn.transaction():
        repo.append(conversation.id, "system", [{"type": "text", "text": "x"}])


def test_borrador_confirmar_una_sola_vez(conn):
    drafts = DraftRepository(conn)
    conversation = ConversationRepository(conn).create(None, "agente_v1")
    draft = drafts.create(
        conversacion_id=conversation.id,
        fuente_id=None,
        equipo_codigo="EX-03",
        equipo_verificado=False,
        tipo="correctiva",
        descripcion="Revisar",
        prioridad="alta",
        codigo_alarma=None,
        justificacion="Prueba",
    )
    assert draft.estado == "borrador" and draft.equipo_verificado is False
    assert draft.id in [d.id for d in drafts.list("borrador")]

    confirmed = drafts.resolve(draft.id, "confirmada", "Ana")
    assert confirmed.estado == "confirmada" and confirmed.resuelto_en is not None
    assert drafts.resolve(draft.id, "descartada", "Luis") is None  # ya no está en borrador
    assert drafts.get(draft.id).resuelto_por == "Ana"


def test_orden_resuelta_idempotente_con_comentario(conn):
    """Fase 5: create_resolved guarda la orden ya aprobada; si el nodo se repite, no duplica."""
    from uuid import uuid4

    drafts = DraftRepository(conn)
    draft_id = uuid4()
    fields = {
        "id": draft_id,
        "estado": "confirmada",
        "resuelto_por": "Ana",
        "comentario": "Turno 2",
        "conversacion_id": None,
        "fuente_id": None,
        "equipo_codigo": "EX-03",
        "equipo_verificado": True,
        "tipo": "correctiva",
        "descripcion": "Revisar",
        "prioridad": "alta",
        "codigo_alarma": "E-214",
        "justificacion": "Prueba",
    }
    first = drafts.create_resolved(**fields)
    again = drafts.create_resolved(**{**fields, "comentario": "otro"})

    assert first.estado == "confirmada" and first.resuelto_en is not None
    assert again.comentario == "Turno 2"  # on conflict do nothing: no se pisa
    count = conn.execute(
        "select count(*) as n from ordenes_borrador where id = %s", (draft_id,)
    ).fetchone()
    assert count["n"] == 1


def test_resumenes_y_turnos_sin_terminar(conn):
    repo = ConversationRepository(conn)
    finished = repo.create(None, "multiagente_v1")
    repo.append(finished.id, "user", [{"type": "text", "text": "¿Correctivas de EX-03?"}])
    repo.append(finished.id, "assistant", [{"type": "text", "text": "26."}], {"costo_usd": 0.001})
    paused = repo.create(None, "multiagente_v1")
    repo.append(paused.id, "user", [{"type": "text", "text": "Ábreme una OT"}])
    empty = repo.create(None, "multiagente_v1")  # sin mensajes: no sale en la lista

    rows = {row["id"]: row for row in repo.summaries(limit=1000, offset=0)}

    assert finished.id in rows and paused.id in rows and empty.id not in rows
    assert rows[finished.id]["primer_mensaje"][0]["text"] == "¿Correctivas de EX-03?"
    assert rows[finished.id]["actualizado_en"] is not None
    waiting = repo.awaiting_answer("multiagente_v1", limit=10, conversation_id=paused.id)
    assert [row["id"] for row in waiting] == [paused.id]
    assert waiting[0]["ultimo_mensaje"][0]["text"] == "Ábreme una OT"
    assert repo.awaiting_answer("multiagente_v1", limit=10, conversation_id=finished.id) == []
    assert repo.awaiting_answer("agente_v1", limit=10, conversation_id=paused.id) == []
    all_waiting = {row["id"] for row in repo.awaiting_answer("multiagente_v1", limit=1000)}
    assert paused.id in all_waiting and finished.id not in all_waiting
