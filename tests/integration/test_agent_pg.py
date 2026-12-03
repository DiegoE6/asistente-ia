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
