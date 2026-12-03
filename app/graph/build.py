"""Arma el `StateGraph`: nodos, aristas y a dónde sigue cada uno.

    entrada ─► router ─┬─► agente_manual ────┐
                       ├─► agente_historial ─┴─► sintesis ─┬─► agente_ordenes ─► aprobacion ─┐
                       │      (en paralelo)                │        (interrupt)              │
                       │                                   └──────────────► revision_salida ◄┘
                       └─► fuera_de_tema ─► fin                               │
                                                                              ▼ fin

Paralelo: `add_conditional_edges` con una función que regresa una LISTA de nodos hace que
LangGraph los corra en el mismo paso ("superstep"), cada uno en su hilo. La síntesis corre en
el paso siguiente, cuando terminaron todos los que se activaron (fan-in).
"""

import time
from collections.abc import Callable
from typing import Any

from langgraph.config import get_stream_writer
from langgraph.errors import GraphInterrupt
from langgraph.graph import END, START, StateGraph
from langgraph.runtime import Runtime

from app.graph.deps import GraphDeps
from app.graph.nodes import (
    aprobacion,
    entrada,
    fuera_de_tema,
    route_after_orders,
    route_after_synthesis,
    sintesis,
)
from app.graph.review import revision_salida
from app.graph.router import route_after_router, router
from app.graph.state import GraphState
from app.graph.subagents import agente_historial, agente_manual, agente_ordenes

Node = Callable[[GraphState, Runtime[GraphDeps]], dict[str, Any]]


def traced(name: str, node: Node) -> Node:
    """Envuelve un nodo para mandar el evento `nodo` al empezar y al terminar (o pausar)."""

    def wrapped(state: GraphState, runtime: Runtime[GraphDeps]) -> dict[str, Any]:
        writer = get_stream_writer()
        writer({"event": "nodo", "data": {"nodo": name, "fase": "inicio"}})
        start = time.perf_counter()
        try:
            result = node(state, runtime)
        except GraphInterrupt:
            writer({"event": "nodo", "data": {"nodo": name, "fase": "pausa"}})
            raise
        ms = round((time.perf_counter() - start) * 1000)
        writer({"event": "nodo", "data": {"nodo": name, "fase": "fin", "ms": ms}})
        return result

    wrapped.__name__ = name
    return wrapped


NODES: dict[str, Node] = {
    "entrada": entrada,
    "router": router,
    "agente_manual": agente_manual,
    "agente_historial": agente_historial,
    "fuera_de_tema": fuera_de_tema,
    "sintesis": sintesis,
    "agente_ordenes": agente_ordenes,
    "aprobacion": aprobacion,
    "revision_salida": revision_salida,
}


def build_graph() -> StateGraph:
    graph = StateGraph(GraphState, context_schema=GraphDeps)
    for name, node in NODES.items():
        graph.add_node(name, traced(name, node))
    graph.add_edge(START, "entrada")
    graph.add_edge("entrada", "router")
    graph.add_conditional_edges(
        "router",
        route_after_router,
        ["agente_manual", "agente_historial", "sintesis", "fuera_de_tema"],
    )
    # Dos aristas separadas (no `add_edge([a, b], ...)`): si solo se activó una rama, la
    # síntesis no se queda esperando a la otra.
    graph.add_edge("agente_manual", "sintesis")
    graph.add_edge("agente_historial", "sintesis")
    graph.add_conditional_edges(
        "sintesis", route_after_synthesis, ["agente_ordenes", "revision_salida"]
    )
    graph.add_conditional_edges(
        "agente_ordenes", route_after_orders, ["aprobacion", "revision_salida"]
    )
    graph.add_edge("aprobacion", "revision_salida")
    graph.add_edge("revision_salida", END)
    graph.add_edge("fuera_de_tema", END)
    return graph


def mermaid() -> str:
    """El diagrama que genera LangGraph (para `GET /v2/agente/grafo` y la nota de la fase)."""
    return build_graph().compile().get_graph().draw_mermaid()
