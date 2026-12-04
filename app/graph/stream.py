"""Corre el grafo y traduce lo que pasa a eventos SSE.

`graph.stream(..., stream_mode=["custom", "updates"])` entrega pares (modo, dato):
- "custom": los eventos que mandan los nodos con el stream writer (`texto`, `herramienta`...);
- "updates": lo que cambió cada nodo; ahí aparece `__interrupt__` cuando el grafo se pausa.
"""

import logging
from collections.abc import Callable, Iterator
from dataclasses import dataclass
from typing import Any

import anthropic
from fastapi.sse import ServerSentEvent
from langgraph.types import Command

from app.agent.loop import AgentStore
from app.graph.build import build_graph
from app.graph.deps import GraphDeps
from app.llm.errors import translate
from app.llm.prompts import GRAPH_VERSION
from app.observability.context import current_trace_id

logger = logging.getLogger(__name__)


@dataclass
class GraphResources:
    """Lo que se abre por petición: repositorios (con su conexión), el checkpointer y el
    candado de la conversación. `close` libera todo (también el candado)."""

    store: AgentStore
    checkpointer: Any
    try_lock: Callable[[Any], bool]
    close: Callable[[], None]


@dataclass
class GraphRun:
    resources: GraphResources
    deps: GraphDeps
    graph_input: dict[str, Any] | Command
    user_text: str | None  # se guarda en `mensajes` al empezar (None al reanudar)


def compile_graph(checkpointer: Any):
    return build_graph().compile(checkpointer=checkpointer)


def thread_config(conversation_id: Any) -> dict[str, Any]:
    return {"configurable": {"thread_id": str(conversation_id)}}


def pending_interrupt(snapshot: Any) -> dict[str, Any] | None:
    """La orden que espera aprobación, si el hilo está pausado en un interrupt."""
    for task in snapshot.tasks:
        for item in task.interrupts:
            return item.value
    return None


def spent_so_far(snapshot: Any) -> float:
    return sum(n.get("costo_usd", 0.0) for n in snapshot.values.get("por_nodo", []))


def _event(name: str, data: dict[str, Any]) -> ServerSentEvent:
    return ServerSentEvent(event=name, data=data)


def run_graph(run: GraphRun) -> Iterator[ServerSentEvent]:
    try:
        yield from _run(run)
    finally:
        run.resources.close()


def _run(run: GraphRun) -> Iterator[ServerSentEvent]:
    deps = run.deps
    conversations = deps.store.conversations
    conversation_id = deps.conversation_id
    if run.user_text is not None:
        conversations.append(conversation_id, "user", [{"type": "text", "text": run.user_text}])
    graph = compile_graph(run.resources.checkpointer)
    config = thread_config(conversation_id)
    failed = False
    try:
        for mode, chunk in graph.stream(
            run.graph_input, config, context=deps, stream_mode=["custom", "updates"]
        ):
            if mode == "custom":
                yield _event(chunk["event"], chunk["data"])
            elif "__interrupt__" in chunk:
                for item in chunk["__interrupt__"]:
                    yield _event(
                        "aprobacion_requerida",
                        {**item.value, "conversacion_id": str(conversation_id)},
                    )
    except anthropic.AnthropicError as exc:
        failed = True
        error = translate(exc)
        yield _event("error", {"codigo": error.codigo, "mensaje": error.mensaje})
    except Exception:  # un error nuestro no debe dejar el stream colgado
        failed = True
        logger.exception("Error inesperado en el grafo")
        yield _event("error", {"codigo": "error_interno", "mensaje": "Falló el agente."})

    snapshot = graph.get_state(config)
    values = snapshot.values
    paused = pending_interrupt(snapshot) is not None
    nodes = values.get("por_nodo", [])
    total = {
        "modelo": deps.model,
        "tokens_entrada": sum(n["tokens_entrada"] for n in nodes),
        "tokens_salida": sum(n["tokens_salida"] for n in nodes),
        "tokens_cache_escritura": sum(n.get("tokens_cache_escritura", 0) for n in nodes),
        "tokens_cache_lectura": sum(n.get("tokens_cache_lectura", 0) for n in nodes),
        "costo_usd": round(sum(n["costo_usd"] for n in nodes), 6),
    }
    trace_id = current_trace_id()
    if failed:
        stop_reason = "error"
    elif paused:
        stop_reason = "esperando_aprobacion"
    elif deps.budget.exhausted():
        stop_reason = "presupuesto"
    else:
        stop_reason = "end_turn"
    if not paused and not failed:
        conversations.append(
            conversation_id,
            "assistant",
            [{"type": "text", "text": values.get("respuesta", "")}],
            {**total, "trace_id": trace_id},
        )
    yield _event(
        "uso",
        {
            "uso": total,
            "iteraciones": sum(n.get("iteraciones", 0) for n in nodes),
            "por_nodo": nodes,
            "conversacion_id": str(conversation_id),
            "prompt_version": GRAPH_VERSION,
            "stop_reason": stop_reason,
            "trace_id": trace_id,
        },
    )
    logger.info(
        "Grafo: conversacion=%s costo_usd=%.6f stop=%s",
        conversation_id,
        total["costo_usd"],
        stop_reason,
    )
