"""Los sub-agentes: cada uno es el ciclo de tool use de la fase 4 con SU lista de herramientas
(mínimo privilegio), su prompt y su límite de iteraciones.

Corren "en silencio": no mandan `texto` al usuario (eso lo hace la síntesis), solo los
eventos de sus herramientas. Lo que encuentran va al estado como un *hallazgo*:
su conclusión, las consultas SQL con sus resultados, los fragmentos de manual y la evidencia
(todo el texto que regresaron las herramientas) para la revisión de salida.
"""

import sqlite3
from contextlib import closing
from pathlib import Path
from typing import Any

from langgraph.runtime import Runtime

from app.agent.tool_loop import LoopResult, drain, tool_loop
from app.agent.tools import Tool, ToolContext, TurnState, history, manual, work_orders
from app.graph.deps import GraphDeps, context_block, emitter
from app.graph.state import GraphState
from app.llm.prompts import (
    HISTORY_AGENT_PROMPT,
    MANUAL_AGENT_PROMPT,
    ORDERS_AGENT_PROMPT,
    load_prompt,
)
from app.sources.readonly import open_readonly

MANUAL_TOOLS: list[Tool] = [manual.TOOL]
HISTORY_TOOLS: list[Tool] = [history.DESCRIBE_TOOL, history.QUERY_TOOL]
ORDER_TOOLS: list[Tool] = [work_orders.PROPOSE_TOOL]


def _context(deps: GraphDeps, state: GraphState, turn_state: TurnState) -> ToolContext:
    return ToolContext(
        settings=deps.settings,
        source=deps.source,
        source_path=deps.source_path,
        conversation_id=deps.conversation_id,
        # El mensaje ORIGINAL del usuario: con él se decide si pidió una orden.
        user_message=state["mensaje"],
        fragments=deps.store.fragments,
        load_embedder=deps.load_embedder,
        load_reranker=deps.load_reranker,
        drafts=deps.store.drafts,
        state=turn_state,
    )


def _run(
    deps: GraphDeps,
    state: GraphState,
    *,
    agent: str,
    prompt_version: str,
    tools: list[Tool],
    max_iterations: int,
    text: str,
) -> tuple[LoopResult, TurnState]:
    turn_state = TurnState()
    loop = tool_loop(
        deps.client,
        deps.settings,
        model=deps.model,
        system=load_prompt(prompt_version).texto,
        tools=tools,
        messages=[
            {
                "role": "user",
                "content": [
                    {"type": "text", "text": context_block(deps, state["mensaje"])},
                    {"type": "text", "text": text},
                ],
            }
        ],
        context=_context(deps, state, turn_state),
        budget=deps.budget,
        max_iterations=max_iterations,
        stream_text=False,
        operation=agent,
        prompt_version=prompt_version,
    )
    return drain(loop, emitter(agent)), turn_state


def equipment_model(path: Path, code: str) -> str | None:
    """El modelo del equipo según la base activa (solo lectura), o None si no se puede saber.

    Con el modelo, el agente del manual filtra la búsqueda a SU manual en vez de buscar en
    todos. Si la base no tiene tabla `equipos` (bases subidas), simplemente no hay pista.
    """
    try:
        with closing(open_readonly(path)) as conn:
            row = conn.execute(
                "select modelo from equipos where upper(codigo) = upper(?) limit 1", (code,)
            ).fetchone()
    except sqlite3.Error:
        return None
    return str(row[0]) if row and row[0] else None


def _usage(node: str, deps: GraphDeps, result: LoopResult) -> dict[str, Any]:
    return {"nodo": node, "iteraciones": result.iterations, **result.total(deps.model).model_dump()}


def tool_evidence(messages: list[dict[str, Any]]) -> tuple[list[str], list[dict[str, Any]]]:
    """Del historial del ciclo: el texto de cada resultado de herramienta (evidencia) y las
    consultas SQL que funcionaron, con su resultado."""
    inputs: dict[str, dict[str, Any]] = {}
    evidence: list[str] = []
    sqls: list[dict[str, Any]] = []
    for message in messages:
        if not isinstance(message["content"], list):
            continue
        for block in message["content"]:
            if block.get("type") == "tool_use":
                inputs[block["id"]] = block
            elif block.get("type") == "tool_result":
                content = block.get("content")
                if isinstance(content, list):  # search_result del manual
                    for inner in content:
                        evidence += [c.get("text", "") for c in inner.get("content", [])]
                    continue
                evidence.append(str(content))
                call = inputs.get(block["tool_use_id"], {})
                if call.get("name") == "consultar_historial" and not block.get("is_error"):
                    sqls.append(
                        {
                            "consulta": call["input"].get("sql", ""),
                            "proposito": call["input"].get("proposito", ""),
                            "resultado": str(content),
                        }
                    )
    return evidence, sqls


def _skipped(agent: str) -> dict[str, Any]:
    return {
        "hallazgos": [
            {
                "agente": agent,
                "texto": "(No se consultó: la pregunta ya llegó al presupuesto.)",
                "stop_reason": "presupuesto",
                "fragmentos": [],
                "sqls": [],
                "evidencia": [],
            }
        ]
    }


def agente_manual(state: GraphState, runtime: Runtime[GraphDeps]) -> dict[str, Any]:
    deps = runtime.context
    if deps.budget.exhausted():
        return _skipped("manual")
    hint = ""
    if code := state.get("equipo_codigo"):
        hint = f"\nEquipo mencionado: {code}"
        if model := equipment_model(deps.source_path, code):
            hint += f" (modelo {model}: úsalo como equipo_modelo en buscar_manual)"
    result, turn_state = _run(
        deps,
        state,
        agent="manual",
        prompt_version=MANUAL_AGENT_PROMPT,
        tools=MANUAL_TOOLS,
        max_iterations=deps.settings.grafo_iter_manual,
        text=f"<pregunta>\n{state['consulta']}{hint}\n</pregunta>",
    )
    evidence, _ = tool_evidence(result.messages)
    return {
        "hallazgos": [
            {
                "agente": "manual",
                "texto": result.text,
                "stop_reason": result.stop_reason,
                # Los fragmentos completos: la síntesis los vuelve a mandar como search_result
                # para que las citas nativas salgan en la respuesta final.
                "fragmentos": [f.model_dump(mode="json") for f in turn_state.fragments.values()],
                "sqls": [],
                "evidencia": evidence,
            }
        ],
        "por_nodo": [_usage("agente_manual", deps, result)],
    }


def agente_historial(state: GraphState, runtime: Runtime[GraphDeps]) -> dict[str, Any]:
    deps = runtime.context
    if deps.budget.exhausted():
        return _skipped("historial")
    hint = f"\nEquipo mencionado: {state['equipo_codigo']}" if state.get("equipo_codigo") else ""
    result, _ = _run(
        deps,
        state,
        agent="historial",
        prompt_version=HISTORY_AGENT_PROMPT,
        tools=HISTORY_TOOLS,
        max_iterations=deps.settings.grafo_iter_historial,
        text=f"<pregunta>\n{state['consulta']}{hint}\n</pregunta>",
    )
    evidence, sqls = tool_evidence(result.messages)
    return {
        "hallazgos": [
            {
                "agente": "historial",
                "texto": result.text,
                "stop_reason": result.stop_reason,
                "fragmentos": [],
                "sqls": sqls,
                "evidencia": evidence,
            }
        ],
        "por_nodo": [_usage("agente_historial", deps, result)],
    }


def agente_ordenes(state: GraphState, runtime: Runtime[GraphDeps]) -> dict[str, Any]:
    """Prepara la orden con los hallazgos ya sintetizados. No la guarda: la propuesta queda en
    el estado y el nodo `aprobacion` se la pasa a una persona."""
    deps = runtime.context
    summary = state.get("respuesta", "")[:3000]
    hint = f"\nEquipo detectado: {state['equipo_codigo']}" if state.get("equipo_codigo") else ""
    result, turn_state = _run(
        deps,
        state,
        agent="ordenes",
        prompt_version=ORDERS_AGENT_PROMPT,
        tools=ORDER_TOOLS,
        max_iterations=deps.settings.grafo_iter_ordenes,
        text=(
            f"<pedido_del_usuario>\n{state['mensaje']}{hint}\n</pedido_del_usuario>\n\n"
            f"<diagnostico>\n{summary or '(sin diagnóstico previo)'}\n</diagnostico>"
        ),
    )
    update: dict[str, Any] = {
        "propuesta": turn_state.proposal,
        "por_nodo": [_usage("agente_ordenes", deps, result)],
    }
    if turn_state.proposal is None:
        # No hubo propuesta (equipo inexistente, presupuesto...): se explica al usuario.
        note = f"\n\n{result.text or 'No pude preparar la orden.'}"
        emitter()("texto", {"texto": note})
        update["respuesta"] = state.get("respuesta", "") + note
    return update
