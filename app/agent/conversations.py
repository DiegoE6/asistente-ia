"""Vistas de las conversaciones para la interfaz: la lista de la barra lateral y los turnos
(pregunta y respuesta en texto) para reabrir una conversación.

Solo texto: el recorrido de herramientas y las citas de turnos anteriores no se reconstruyen
(v2 no guarda las citas y v1 las guarda en el formato crudo de la API de Anthropic).
"""

from datetime import datetime
from typing import Any, Literal
from uuid import UUID

from pydantic import BaseModel

from app.agent.memory import StoredMessage, split_turns
from app.llm.prompts import GRAPH_VERSION

QUESTION_PREVIEW_CHARS = 120

Version = Literal["v1", "v2"]


class ConversationSummary(BaseModel):
    id: UUID
    version: Version
    fuente_id: UUID | None
    fuente_nombre: str | None
    primera_pregunta: str
    creado_en: datetime
    actualizado_en: datetime


class TurnUsage(BaseModel):
    tokens_entrada: int = 0
    tokens_salida: int = 0
    costo_usd: float = 0.0
    trace_id: str | None = None  # fase 8: el de la respuesta final, para votar al recargar


class Turn(BaseModel):
    pregunta: str
    respuesta: str | None  # None: el turno no terminó (en v2, esperando aprobación)
    uso: TurnUsage
    creado_en: datetime | None


def version_of(prompt_version: str) -> Version:
    """La familia de una conversación: "v2" el grafo (/v2/agente), "v1" el agente con
    herramientas (/v1/agente) en cualquiera de sus prompts (agente_v1, agente_v2, ...)."""
    return "v2" if prompt_version == GRAPH_VERSION else "v1"


def same_family(prompt_version: str, expected: str) -> bool:
    """Fase 12: una conversación empezada con agente_v1 sigue en /v1 con agente_v2, pero una
    del grafo nunca se mezcla con una del agente (ni al revés)."""
    return version_of(prompt_version) == version_of(expected)


def question_text(content: list[dict[str, Any]] | str) -> str:
    """La pregunta escrita por la persona. En v1 el mensaje lleva antes un bloque <contexto>
    (fecha y base), así que la pregunta es el ÚLTIMO bloque de texto."""
    if isinstance(content, str):
        return content
    texts = [b.get("text", "") for b in content if b.get("type") == "text"]
    return texts[-1] if texts else ""


def preview(text: str) -> str:
    text = " ".join(text.split())
    if len(text) <= QUESTION_PREVIEW_CHARS:
        return text
    return text[: QUESTION_PREVIEW_CHARS - 1].rstrip() + "…"


def summary_from_row(row: dict[str, Any]) -> ConversationSummary:
    return ConversationSummary(
        id=row["id"],
        version=version_of(row["prompt_version"]),
        fuente_id=row["fuente_id"],
        fuente_nombre=row["fuente_nombre"],
        primera_pregunta=preview(question_text(row["primer_mensaje"])),
        creado_en=row["creado_en"],
        actualizado_en=row["actualizado_en"],
    )


def build_turns(messages: list[StoredMessage]) -> list[Turn]:
    """Agrupa los mensajes guardados en turnos (pregunta del usuario → respuesta final)."""
    by_order = {m.orden: m for m in messages}
    turns: list[Turn] = []
    for turn in split_turns([{**m.to_api(), "orden": m.orden} for m in messages]):
        start = by_order[turn[0]["orden"]]
        assistant = [by_order[m["orden"]] for m in turn if m["role"] == "assistant"]
        answer = None
        if assistant:
            last = assistant[-1].contenido
            answer = "".join(b.get("text", "") for b in last if b.get("type") == "text")
        usage = TurnUsage()
        for message in assistant:
            uso = message.uso or {}
            usage.tokens_entrada += int(uso.get("tokens_entrada", 0))
            usage.tokens_salida += int(uso.get("tokens_salida", 0))
            usage.costo_usd += float(uso.get("costo_usd", 0.0))
            usage.trace_id = uso.get("trace_id") or usage.trace_id
        turns.append(
            Turn(
                pregunta=question_text(start.contenido) if start.rol == "user" else "",
                respuesta=answer,
                uso=usage,
                creado_en=start.creado_en,
            )
        )
    return turns
