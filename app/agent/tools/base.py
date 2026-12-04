"""Qué es una herramienta del agente y cómo se ejecuta.

Cada herramienta tiene nombre, descripción para el modelo, un modelo Pydantic de entrada (de
él sale el JSON Schema que ve Claude, y con él se valida lo que Claude manda) y una función
que devuelve un resultado acotado. Si la entrada no es válida o algo falla, el resultado va
con `is_error` para que Claude corrija; nunca truena el ciclo.
"""

import json
from collections.abc import Callable
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Protocol
from uuid import UUID

from pydantic import BaseModel, ValidationError

from app.config import Settings
from app.observability.tracing import shorten, tracer
from app.rag.embeddings import Embedder, Reranker
from app.rag.search import Fragment, FragmentSearch
from app.sources.repository import Source


class DraftStore(Protocol):
    def create(self, **fields) -> Any: ...


@dataclass
class TurnState:
    """Lo que el ciclo lleva contado durante una pregunta (un turno)."""

    sql_failures: int = 0
    drafts_created: int = 0
    fragments: dict[str, Fragment] = field(default_factory=dict)  # source -> fragmento
    proposal: dict[str, Any] | None = None  # orden propuesta (fase 5), aún sin guardar


@dataclass
class ToolContext:
    settings: Settings
    source: Source
    source_path: Path
    conversation_id: UUID
    user_message: str  # lo que escribió el usuario en este turno (sin el bloque <contexto>)
    fragments: FragmentSearch
    load_embedder: Callable[[], Embedder]
    load_reranker: Callable[[], Reranker]
    drafts: DraftStore
    state: TurnState


@dataclass
class ToolOutcome:
    content: str | list[dict[str, Any]]  # lo que recibe Claude en el tool_result
    summary: str  # resumen corto para el evento SSE `resultado`
    is_error: bool = False
    events: list[tuple[str, dict[str, Any]]] = field(default_factory=list)  # eventos extra

    @classmethod
    def error(cls, message: str) -> "ToolOutcome":
        return cls(content=message, summary=f"error: {message[:120]}", is_error=True)


@dataclass
class Tool:
    name: str
    description: str
    input_model: type[BaseModel]
    run: Callable[[Any, ToolContext], ToolOutcome]

    def definition(self) -> dict[str, Any]:
        schema = self.input_model.model_json_schema()
        schema.pop("title", None)
        return {
            "name": self.name,
            "description": self.description,
            "input_schema": schema,
            # La entrada llega en streaming sin esperar a que el servidor la junte completa;
            # por eso se valida siempre con Pydantic antes de ejecutar.
            "eager_input_streaming": True,
        }

    def execute(self, raw_input: Any, context: ToolContext) -> ToolOutcome:
        """Valida y corre la herramienta dentro de un span `herramienta <nombre>`."""
        with tracer().start_as_current_span(
            f"herramienta {self.name}",
            attributes={
                "openinference.span.kind": "TOOL",
                "tool.name": self.name,
                "input.value": shorten(json.dumps(raw_input, ensure_ascii=False, default=str)),
            },
        ) as span:
            if isinstance(raw_input, dict) and isinstance(raw_input.get("sql"), str):
                span.set_attribute("db.query.text", shorten(raw_input["sql"]))
            outcome = self._execute(raw_input, context)
            span.set_attribute("output.value", shorten(outcome.summary))
            span.set_attribute("app.error", outcome.is_error)
            return outcome

    def _execute(self, raw_input: Any, context: ToolContext) -> ToolOutcome:
        try:
            params = self.input_model.model_validate(raw_input)
        except ValidationError as exc:
            details = "; ".join(
                f"{'.'.join(str(p) for p in e['loc']) or 'entrada'}: {e['msg']}"
                for e in exc.errors()
            )
            return ToolOutcome.error(f"Entrada inválida para {self.name}: {details}")
        try:
            return self.run(params, context)
        except Exception as exc:  # una herramienta rota no debe tumbar la conversación
            return ToolOutcome.error(f"La herramienta {self.name} falló: {type(exc).__name__}")
