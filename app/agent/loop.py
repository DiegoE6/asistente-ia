"""El ciclo del agente: Claude pide herramientas, la app las ejecuta, Claude sigue.

    mensaje del usuario
          │
          ▼
    ┌───────────────┐  stop_reason == "tool_use"  ┌──────────────────────┐
    │ llamar Claude ├────────────────────────────►│ ejecutar herramientas│
    │  (streaming)  │◄────────────────────────────┤  (tool_result)       │
    └──────┬────────┘                             └──────────────────────┘
           │ end_turn / límite de iteraciones / presupuesto / error
           ▼
    eventos finales: citas y uso

Todo lo que se manda y se recibe se guarda en Postgres (tabla `mensajes`) en cuanto pasa, así
la siguiente pregunta de la conversación tiene el historial. El historial guardado siempre
queda válido para la API: si el ciclo se corta con herramientas pendientes, se agrega un
tool_result de error y un texto del asistente que explica por qué se detuvo.

Las funciones con `yield` son generadores: mandan eventos SSE conforme ocurren. `yield from`
pasa los eventos de otro generador y recibe lo que ese generador devuelve con `return`.
"""

import logging
from collections.abc import Callable, Iterator
from dataclasses import dataclass
from datetime import date
from pathlib import Path
from typing import Any

import anthropic
from fastapi.sse import ServerSentEvent

from app.agent.memory import Conversation, build_history
from app.agent.tool_loop import AgentCita, Budget, CitationTracker, tool_loop
from app.agent.tools import TOOLS, Tool, ToolContext, TurnState
from app.config import Settings
from app.llm.context import context_block
from app.llm.costs import Uso
from app.llm.prompts import AGENT_PROMPT, load_prompt
from app.observability.context import annotate, current_trace_id
from app.rag.embeddings import Embedder, Reranker
from app.sources.repository import Source

logger = logging.getLogger(__name__)

# Una pregunta es "mixta" (para el routing) si el turno consultó el manual y el historial.
MIXED_TOOLS = {"buscar_manual", "consultar_historial"}

__all__ = ["AgentCita", "AgentStore", "AgentTurn", "CitationTracker", "run_turn"]


# --------------------------------------------------------------- dónde se guarda


@dataclass
class AgentStore:
    """Repositorios que usa el agente durante el stream, con su propia conexión."""

    conversations: Any  # ConversationRepository o uno falso
    drafts: Any  # DraftRepository o uno falso
    fragments: Any  # FragmentRepository o uno falso
    close: Callable[[], None] = lambda: None


@dataclass
class AgentTurn:
    """Una pregunta ya validada, lista para correr."""

    store: AgentStore
    conversation: Conversation
    source: Source
    source_path: Path
    message: str
    model: str
    # Herramientas de este turno. None = todas (TOOLS). El modo automático de alarmas (fase 10)
    # pasa la lista SIN crear_borrador_orden: ahí la orden la crea el código, no el modelo.
    tools: list[Tool] | None = None


# --------------------------------------------------------------- el ciclo


def _event(name: str, data: dict[str, Any]) -> ServerSentEvent:
    return ServerSentEvent(event=name, data=data)


def _user_content(turn: AgentTurn, today: date) -> list[dict[str, Any]]:
    """El <contexto> va en el mensaje del usuario y no en el system prompt: así el system
    prompt no cambia entre turnos (ver la estrategia de memoria en memory.py)."""
    context = context_block(today, turn.source.nombre, turn.message)
    return [{"type": "text", "text": context}, {"type": "text", "text": turn.message}]


def run_turn(
    client: anthropic.Anthropic,
    settings: Settings,
    turn: AgentTurn,
    load_embedder: Callable[[], Embedder],
    load_reranker: Callable[[], Reranker],
    today: date | None = None,
) -> Iterator[ServerSentEvent]:
    """Corre una pregunta completa y manda los eventos SSE. Cierra la conexión del agente al
    terminar (pase lo que pase: `finally`)."""
    try:
        yield from _run(client, settings, turn, load_embedder, load_reranker, today)
    finally:
        turn.store.close()


def _run(
    client: anthropic.Anthropic,
    settings: Settings,
    turn: AgentTurn,
    load_embedder: Callable[[], Embedder],
    load_reranker: Callable[[], Reranker],
    today: date | None,
) -> Iterator[ServerSentEvent]:
    prompt = load_prompt(AGENT_PROMPT)
    conversations = turn.store.conversations
    conversation_id = turn.conversation.id
    annotate(conversacion_id=conversation_id, pregunta=turn.message)
    trace_id = current_trace_id()

    def save(role: str, content: list[dict[str, Any]], uso: Uso | None = None) -> None:
        # El trace id va con el uso: al recargar la conversación, cada respuesta sigue ligada a
        # su traza (y al 👍/👎).
        stored = {**uso.model_dump(), "trace_id": trace_id} if uso is not None else None
        conversations.append(conversation_id, role, content, stored)

    previous = [m.to_api() for m in conversations.messages(conversation_id)]
    user_message = {"role": "user", "content": _user_content(turn, today or date.today())}
    save("user", user_message["content"])
    messages, dropped = build_history(previous, user_message, settings.agente_memoria_tokens)

    state = TurnState()
    context = ToolContext(
        settings=settings,
        source=turn.source,
        source_path=turn.source_path,
        conversation_id=conversation_id,
        user_message=turn.message,
        fragments=turn.store.fragments,
        load_embedder=load_embedder,
        load_reranker=load_reranker,
        drafts=turn.store.drafts,
        state=state,
    )
    citations = CitationTracker(state)
    budget = Budget(settings.agente_presupuesto_usd)

    def route_model(used: set[str]) -> str:
        """Routing (fase 8): si el turno ya usó manual e historial (pregunta mixta), lo que
        falta, incluida la respuesta final, va con el modelo de routing."""
        if settings.routing_mixtas and used >= MIXED_TOOLS:
            budget.limit_usd = max(budget.limit_usd, settings.routing_presupuesto_usd)
            return settings.routing_modelo
        return turn.model

    loop = tool_loop(
        client,
        settings,
        model=turn.model,
        system=prompt.texto,
        tools=turn.tools if turn.tools is not None else TOOLS,
        messages=messages,
        context=context,
        budget=budget,
        max_iterations=settings.agente_max_iteraciones,
        citations=citations,
        save=save,
        prompt_version=prompt.version,
        route_model=route_model,
    )
    # Pasa cada evento del ciclo como SSE y recibe el resultado al final.
    while True:
        try:
            name, data = next(loop)
        except StopIteration as stop:
            result = stop.value
            break
        yield _event(name, data)

    total = result.total(turn.model)
    yield _event("citas", {"citas": [c.model_dump() for c in citations.citas.values()]})
    yield _event(
        "uso",
        {
            "uso": total.model_dump(),
            "iteraciones": result.iterations,
            "conversacion_id": str(conversation_id),
            "prompt_version": prompt.version,
            "stop_reason": result.stop_reason,
            "turnos_recortados": dropped,
            "trace_id": trace_id,
            "modelos": sorted(set(result.models)),
        },
    )
    logger.info(
        "Agente: conversacion=%s iteraciones=%d costo_usd=%.6f stop=%s",
        conversation_id,
        result.iterations,
        total.costo_usd,
        result.stop_reason,
    )
