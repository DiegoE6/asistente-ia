"""Lo que los nodos necesitan y no va en el estado (no se serializa ni se guarda).

LangGraph se lo pasa a cada nodo como `runtime.context` (el argumento `context=` de `stream`).
"""

from collections.abc import Callable
from dataclasses import dataclass, field
from datetime import date
from pathlib import Path
from typing import Any
from uuid import UUID

import anthropic
from langgraph.config import get_stream_writer

from app.agent.loop import AgentStore
from app.agent.tool_loop import Budget
from app.config import Settings
from app.rag.embeddings import Embedder, Reranker
from app.sources.repository import Source


@dataclass
class GraphDeps:
    client: anthropic.Anthropic
    settings: Settings
    model: str
    store: AgentStore
    source: Source
    source_path: Path
    conversation_id: UUID
    load_embedder: Callable[[], Embedder]
    load_reranker: Callable[[], Reranker]
    budget: Budget
    today: date = field(default_factory=date.today)


def emitter(agent: str | None = None) -> Callable[[str, dict[str, Any]], None]:
    """Función para mandar un evento SSE desde un nodo. Usa el *stream writer* de LangGraph
    (modo "custom"): el evento sale por `graph.stream` aunque el nodo corra en otro hilo.
    Con `agent`, los eventos de herramientas llevan qué sub-agente las usó."""
    writer = get_stream_writer()

    def emit(name: str, data: dict[str, Any]) -> None:
        if agent is not None and name in {"herramienta", "resultado", "sql"}:
            data = {**data, "agente": agent}
        writer({"event": name, "data": data})

    return emit


def context_block(deps: GraphDeps) -> str:
    return (
        f"<contexto>\nFecha de hoy: {deps.today.isoformat()}\n"
        f"Base activa: {deps.source.nombre}\n</contexto>"
    )
