"""Diagnóstico automático de una alarma con el agente v1 (el recomendado en la fase 7).

La pregunta se arma EN CÓDIGO con los campos ya validados del evento (códigos con regex y
números con rango) y con datos de la planta (nombre del equipo, descripción de la alarma). No
hay ningún texto libre del payload que llegue al modelo.

El agente corre con las mismas reglas que en el chat (citas al manual, SQL de solo lectura
con límite de filas y tiempo), pero SIN la herramienta `crear_borrador_orden`: aquí el borrador
lo crea el código (ver `processor.py`), nunca el modelo.
"""

from collections.abc import Callable
from dataclasses import dataclass, field
from datetime import datetime
from pathlib import Path
from typing import Any
from uuid import UUID
from zoneinfo import ZoneInfo

import anthropic

from app.agent.loop import AgentStore, AgentTurn, run_turn
from app.agent.tools import TOOLS
from app.config import Settings
from app.integrations.events import StoredEvent, format_lecturas
from app.integrations.plant import AlarmContext
from app.llm.prompts import AGENT_PROMPT
from app.rag.embeddings import Embedder, Reranker
from app.sources.repository import Source

# Las herramientas del modo automático: todas menos la de crear órdenes y (fase 12) la de
# riesgo, que no forma parte del flujo automático de alarmas.
AUTO_EXCLUDED = {"crear_borrador_orden", "riesgo_de_falla"}
AUTO_TOOLS = [tool for tool in TOOLS if tool.name not in AUTO_EXCLUDED]


@dataclass
class Diagnosis:
    conversacion_id: UUID
    texto: str = ""
    citas: list[dict[str, Any]] = field(default_factory=list)
    consultas: list[str] = field(default_factory=list)
    costo_usd: float = 0.0
    stop_reason: str | None = None
    error: str | None = None


# (evento, contexto de la planta, base, ruta, callback con el id de la conversación) -> diagnóstico
Diagnoser = Callable[[StoredEvent, AlarmContext, Source, Path, Callable[[UUID], None]], Diagnosis]


def local_time(value: datetime, timezone: str) -> str:
    return value.astimezone(ZoneInfo(timezone)).strftime("%Y-%m-%d %H:%M")


def build_question(event: StoredEvent, ctx: AlarmContext, timezone: str) -> str:
    """La pregunta para el agente, solo con valores validados y datos de la planta."""
    equipo = ctx.equipo_codigo
    if ctx.equipo_nombre:
        equipo += f" ({ctx.equipo_nombre}"
        equipo += f", modelo {ctx.modelo})" if ctx.modelo else ")"
    alarma = event.codigo_alarma
    if ctx.alarma_descripcion:
        alarma += f" ({ctx.alarma_descripcion})"
    cuando = local_time(event.ocurrio_en, timezone)
    return (
        f"Se disparó la alarma {alarma} con severidad {event.severidad} en el equipo {equipo}"
        f" el {cuando}. Lecturas: {format_lecturas(event.lecturas)}."
        " Diagnostica en pocas líneas: 1) qué dice el manual de esta alarma (causa probable y"
        " pasos a revisar, empezando por la seguridad), con cita; 2) cuántas veces ha ocurrido"
        " esta alarma en este equipo y cuál fue la última solución registrada; 3) qué revisar"
        " primero con estas lecturas. No abras órdenes: el sistema crea el borrador."
    )


def collect(events: Any, diagnosis: Diagnosis) -> Diagnosis:
    """Recorre los eventos SSE del agente y junta texto, citas, consultas y costo."""
    texts: list[str] = []
    for event in events:
        data = event.data if isinstance(event.data, dict) else {}
        if event.event == "texto":
            texts.append(data.get("texto", ""))
        elif event.event == "citas":
            diagnosis.citas = data.get("citas", [])
        elif event.event == "sql" and not data.get("error") and data.get("consulta"):
            diagnosis.consultas.append(data["consulta"])
        elif event.event == "uso":
            diagnosis.costo_usd = float(data.get("uso", {}).get("costo_usd", 0.0))
            diagnosis.stop_reason = data.get("stop_reason")
        elif event.event == "error":
            diagnosis.error = data.get("mensaje") or "error del agente"
    diagnosis.texto = "".join(texts).strip()
    return diagnosis


def agent_diagnoser(
    settings: Settings,
    client: anthropic.Anthropic,
    open_store: Callable[[], AgentStore],
    load_embedder: Callable[[], Embedder],
    load_reranker: Callable[[], Reranker],
) -> Diagnoser:
    # Presupuesto propio por evento y sin routing a otro modelo: el costo queda acotado.
    auto_settings = settings.model_copy(
        update={"agente_presupuesto_usd": settings.alarma_presupuesto_usd, "routing_mixtas": False}
    )

    def diagnose(
        event: StoredEvent,
        ctx: AlarmContext,
        source: Source,
        path: Path,
        on_conversation: Callable[[UUID], None],
    ) -> Diagnosis:
        store = open_store()
        try:
            conversation = store.conversations.create(source.id, AGENT_PROMPT)
            on_conversation(conversation.id)  # se liga al evento ya: el chat no la lista
        except BaseException:
            store.close()
            raise
        turn = AgentTurn(
            store=store,
            conversation=conversation,
            source=source,
            source_path=path,
            message=build_question(event, ctx, settings.planta_zona_horaria),
            model=settings.anthropic_model,
            tools=AUTO_TOOLS,
        )
        stream = run_turn(client, auto_settings, turn, load_embedder, load_reranker)
        return collect(stream, Diagnosis(conversacion_id=conversation.id))

    return diagnose
