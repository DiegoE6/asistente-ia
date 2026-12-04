"""Nodo `router`: decide qué sub-agentes necesita la pregunta, con una salida estructurada.

Una sola llamada barata (Haiku, effort bajo) que regresa JSON validado con Pydantic:
intenciones (pueden ser varias), equipo mencionado, si es fuera de tema y la pregunta reescrita
para entenderse sola ("¿y la de ayer?" -> "alarmas de EX-03 del 2026-12-02"). Así los
sub-agentes reciben solo esa pregunta y no el historial completo.
"""

import logging
from typing import Any, Literal

import anthropic
from langgraph.runtime import Runtime
from pydantic import BaseModel, Field, ValidationError

from app.agent.tools.work_orders import asks_for_work_order
from app.graph.deps import GraphDeps, context_block, emitter
from app.graph.state import GraphState
from app.llm.cache import cached_system
from app.llm.prompts import ROUTER_PROMPT, load_prompt
from app.observability.llm import llm_call

logger = logging.getLogger(__name__)


class RouterDecision(BaseModel):
    intenciones: list[Literal["manual", "historial", "orden"]] = Field(
        description="Qué se necesita: manual (manuales de equipos), historial (base de datos de "
        "la planta), orden (el usuario pide abrir una orden de trabajo). Pueden ser varias."
    )
    equipo_codigo: str | None = Field(description="Código del equipo mencionado, p. ej. EX-03")
    fuera_de_tema: bool = Field(description="True si no es de mantenimiento de planta")
    consulta: str = Field(
        description="La pregunta reescrita para entenderse sin el historial de la conversación"
    )


ROUTER_SCHEMA = anthropic.transform_schema(RouterDecision)


def memory_block(turns: list[dict[str, Any]], limit: int, max_chars: int = 600) -> str:
    """Los últimos turnos, solo texto y recortados: nunca thinking ni herramientas."""
    if not turns or limit <= 0:
        return ""
    lines = []
    for turn in turns[-limit:]:
        answer = turn.get("respuesta", "")
        if len(answer) > max_chars:
            answer = answer[:max_chars] + "…"
        lines.append(f"Usuario: {turn.get('pregunta', '')}\nAsistente: {answer}")
    return "<memoria>\n" + "\n\n".join(lines) + "\n</memoria>"


def router(state: GraphState, runtime: Runtime[GraphDeps]) -> dict[str, Any]:
    deps = runtime.context
    settings = deps.settings
    message = state["mensaje"]
    parts = [
        context_block(deps, message),
        memory_block(state.get("turnos", []), settings.grafo_memoria_turnos),
    ]
    parts.append(f"<pregunta>\n{message}\n</pregunta>")
    with llm_call(settings, deps.model, "router", prompt_version=ROUTER_PROMPT) as call:
        response = deps.client.messages.create(
            model=deps.model,
            max_tokens=settings.grafo_router_max_tokens,
            system=cached_system(settings, load_prompt(ROUTER_PROMPT).texto),
            messages=[{"role": "user", "content": "\n\n".join(p for p in parts if p)}],
            output_config={
                "effort": settings.anthropic_effort,
                "format": {"type": "json_schema", "schema": ROUTER_SCHEMA},
            },
        )
        uso = call.finish(response.usage, response.stop_reason)
    deps.budget.add(uso.costo_usd)
    raw = "".join(b.text for b in response.content if b.type == "text")
    try:
        decision = RouterDecision.model_validate_json(raw)
    except ValidationError:
        # Sin decisión válida no se adivina: se consultan manual e historial (lo más seguro).
        logger.warning("Router: respuesta inválida (%s); se usan manual e historial", raw[:200])
        decision = RouterDecision(
            intenciones=["manual", "historial"],
            equipo_codigo=None,
            fuera_de_tema=False,
            consulta=message,
        )
    intents = list(dict.fromkeys(decision.intenciones))  # sin repetidos, en orden
    # La orden solo procede si el usuario la pidió en SU mensaje (defensa de la fase 4, en
    # código). El router solo no basta: podría equivocarse o ser engañado.
    asked = asks_for_work_order(message)
    if "orden" in intents and not asked:
        logger.info("Router dijo 'orden' pero el mensaje no la pide; se ignora")
    off_topic = decision.fuera_de_tema and not intents
    asks_order = "orden" in intents and asked
    # Para la interfaz: qué decidió el router (la consola y el chip del equipo lo muestran).
    emitter()(
        "ruta",
        {
            "intenciones": intents,
            "equipo_codigo": decision.equipo_codigo,
            "fuera_de_tema": off_topic,
            "pide_orden": asks_order,
        },
    )
    return {
        "consulta": decision.consulta.strip() or message,
        "intenciones": intents,
        "equipo_codigo": decision.equipo_codigo,
        "fuera_de_tema": off_topic,
        "pide_orden": asks_order,
        "por_nodo": [{"nodo": "router", "iteraciones": 1, **uso.model_dump()}],
    }


def route_after_router(state: GraphState) -> list[str] | str:
    """A qué nodos sigue. Regresar una lista hace que LangGraph los corra en paralelo."""
    if state.get("fuera_de_tema"):
        return "fuera_de_tema"
    branches = [
        node
        for intent, node in (("manual", "agente_manual"), ("historial", "agente_historial"))
        if intent in state.get("intenciones", [])
    ]
    return branches or "sintesis"
