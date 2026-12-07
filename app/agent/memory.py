"""Memoria del agente: conversaciones y mensajes en Postgres, y el historial que se manda.

Estrategia (compatible con el chequeo de historial de los bloques thinking de la API: cada
bloque de razonamiento va firmado con todo lo que había antes en la conversación, y si eso
cambia la API responde 400):

1. El system prompt y la lista de herramientas no cambian dentro de una conversación. Lo que
   cambia por turno (fecha, base activa) va en un bloque <contexto> del mensaje del usuario,
   que se queda en el historial.
2. Solo se mandan los bloques thinking del turno actual. Quitar los más viejos (desde el
   principio) está permitido; el texto, los tool_use y los tool_result se quedan.
3. El recorte se hace solo al inicio de un turno y por turnos completos (desde un mensaje de
   texto del usuario hasta antes del siguiente): los pares tool_use/tool_result nunca se
   separan y el historial siempre empieza con un mensaje del usuario. Dentro de un turno el
   historial solo crece.

En la base siempre queda el historial completo; el recorte solo afecta lo que se manda.
"""

import json
from datetime import datetime
from typing import Any, Literal
from uuid import UUID

import psycopg
from psycopg.types.json import Jsonb
from pydantic import BaseModel

THINKING_TYPES = {"thinking", "redacted_thinking"}


class Conversation(BaseModel):
    id: UUID
    fuente_id: UUID | None
    prompt_version: str
    creado_en: datetime


class StoredMessage(BaseModel):
    orden: int
    rol: Literal["user", "assistant"]
    contenido: list[dict[str, Any]]
    uso: dict[str, Any] | None = None
    creado_en: datetime | None = None

    def to_api(self) -> dict[str, Any]:
        return {"role": self.rol, "content": self.contenido}


class ConversationRepository:
    def __init__(self, conn: psycopg.Connection) -> None:
        self.conn = conn

    def create(self, fuente_id: UUID | None, prompt_version: str) -> Conversation:
        row = self.conn.execute(
            "insert into conversaciones (fuente_id, prompt_version) values (%s, %s) returning *",
            (fuente_id, prompt_version),
        ).fetchone()
        return Conversation(**row)

    def get(self, conversation_id: UUID) -> Conversation | None:
        row = self.conn.execute(
            "select * from conversaciones where id = %s", (conversation_id,)
        ).fetchone()
        return Conversation(**row) if row else None

    def messages(self, conversation_id: UUID) -> list[StoredMessage]:
        rows = self.conn.execute(
            "select orden, rol, contenido, uso, creado_en from mensajes"
            " where conversacion_id = %s order by orden",
            (conversation_id,),
        ).fetchall()
        return [StoredMessage(**row) for row in rows]

    def append(
        self,
        conversation_id: UUID,
        rol: str,
        contenido: list[dict[str, Any]],
        uso: dict[str, Any] | None = None,
    ) -> int:
        """Agrega el mensaje al final y devuelve su número de orden."""
        row = self.conn.execute(
            "insert into mensajes (conversacion_id, orden, rol, contenido, uso)"
            " values (%s, (select coalesce(max(orden), 0) + 1 from mensajes"
            "              where conversacion_id = %s), %s, %s, %s)"
            " returning orden",
            (
                conversation_id,
                conversation_id,
                rol,
                Jsonb(contenido),
                Jsonb(uso) if uso is not None else None,
            ),
        ).fetchone()
        return row["orden"]

    def summaries(self, limit: int, offset: int) -> list[dict[str, Any]]:
        """Conversaciones con al menos un mensaje, de la de actividad más reciente a la más
        vieja: su base, su primer mensaje del usuario y cuándo fue el último mensaje.

        Fase 10: sin los diagnósticos automáticos de alarmas (se abren desde la orden o el
        evento, no desde la lista del chat)."""
        return self.conn.execute(
            "select c.id, c.fuente_id, f.nombre as fuente_nombre, c.prompt_version, c.creado_en,"
            "       ultimo.creado_en as actualizado_en, primero.contenido as primer_mensaje"
            " from conversaciones c"
            " left join fuentes_datos f on f.id = c.fuente_id"
            " join lateral (select m.creado_en from mensajes m where m.conversacion_id = c.id"
            "               order by m.orden desc limit 1) ultimo on true"
            " join lateral (select m.contenido from mensajes m where m.conversacion_id = c.id"
            "               and m.rol = 'user' order by m.orden limit 1) primero on true"
            " where not exists (select 1 from eventos_alarma e where e.conversacion_id = c.id)"
            " order by ultimo.creado_en desc, c.id limit %s offset %s",
            (limit, offset),
        ).fetchall()

    def awaiting_answer(
        self, prompt_version: str, limit: int, conversation_id: UUID | None = None
    ) -> list[dict[str, Any]]:
        """Conversaciones cuyo último mensaje es del usuario: el turno no terminó. En v2 son
        las candidatas a estar pausadas esperando aprobación (también un turno que falló)."""
        return self.conn.execute(
            "select c.id, c.fuente_id, f.nombre as fuente_nombre,"
            "       ultimo.contenido as ultimo_mensaje, ultimo.creado_en"
            " from conversaciones c"
            " left join fuentes_datos f on f.id = c.fuente_id"
            " join lateral (select m.rol, m.contenido, m.creado_en from mensajes m"
            "               where m.conversacion_id = c.id order by m.orden desc limit 1)"
            "      ultimo on ultimo.rol = 'user'"
            " where c.prompt_version = %s and (%s::uuid is null or c.id = %s::uuid)"
            " order by ultimo.creado_en desc limit %s",
            (prompt_version, conversation_id, conversation_id, limit),
        ).fetchall()


# ---------------------------------------------------------------- historial para la API


def estimate_tokens(message: dict[str, Any]) -> int:
    """Aproximación: ~4 caracteres por token del JSON del mensaje."""
    return len(json.dumps(message["content"], ensure_ascii=False)) // 4 + 4


def is_turn_start(message: dict[str, Any]) -> bool:
    """Un turno empieza con un mensaje del usuario que no es resultado de herramientas."""
    if message["role"] != "user":
        return False
    content = message["content"]
    if isinstance(content, str):
        return True
    return not any(block.get("type") == "tool_result" for block in content)


def split_turns(messages: list[dict[str, Any]]) -> list[list[dict[str, Any]]]:
    turns: list[list[dict[str, Any]]] = []
    for message in messages:
        if is_turn_start(message) or not turns:
            turns.append([])
        turns[-1].append(message)
    return turns


def strip_thinking(message: dict[str, Any]) -> dict[str, Any]:
    if message["role"] != "assistant" or isinstance(message["content"], str):
        return message
    kept = [b for b in message["content"] if b.get("type") not in THINKING_TYPES]
    return {"role": "assistant", "content": kept or [{"type": "text", "text": "(sin texto)"}]}


def build_history(
    previous: list[dict[str, Any]], current_user: dict[str, Any], max_tokens: int
) -> tuple[list[dict[str, Any]], int]:
    """Historial para el primer request del turno: turnos anteriores (sin thinking, recortados
    desde el más viejo si pasan de `max_tokens`) + el mensaje nuevo. Devuelve también cuántos
    turnos se quitaron."""
    turns = [[strip_thinking(m) for m in turn] for turn in split_turns(previous)]
    budget = max_tokens - estimate_tokens(current_user)
    dropped = 0
    while turns and sum(estimate_tokens(m) for turn in turns for m in turn) > budget:
        turns.pop(0)
        dropped += 1
    # Si quedara un turno "huérfano" que no empieza con texto del usuario, también se quita.
    while turns and not is_turn_start(turns[0][0]):
        turns.pop(0)
        dropped += 1
    history = [m for turn in turns for m in turn]
    return [*history, current_user], dropped


def strip_all_thinking(messages: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """Plan B ante un 400 por un bloque thinking inválido: se quitan todos y se reintenta."""
    return [strip_thinking(m) for m in messages]
