"""Nodos del grafo que no son sub-agentes: entrada, fuera de tema, síntesis y aprobación."""

from typing import Any
from uuid import UUID

from langgraph.runtime import Runtime
from langgraph.types import Overwrite, interrupt

from app.agent.tool_loop import CitationTracker, drain, tool_loop
from app.agent.tools import TurnState
from app.graph.deps import GraphDeps, context_block, emitter
from app.graph.router import memory_block
from app.graph.state import GraphState
from app.graph.subagents import _context
from app.llm.prompts import SYNTHESIS_PROMPT, load_prompt
from app.rag.answer import search_block
from app.rag.search import Fragment

OFF_TOPIC = (
    "Solo puedo ayudarte con temas de mantenimiento de la planta: equipos, fallas, "
    "procedimientos, refacciones, historial y órdenes de trabajo."
)
MAX_TURNS_KEPT = 10


def entrada(state: GraphState, runtime: Runtime[GraphDeps]) -> dict[str, Any]:
    """Empieza un turno: borra lo del turno anterior (los campos con reducer se reemplazan con
    `Overwrite`, si no se seguirían acumulando) y deja la memoria (`turnos`) como está."""
    return {
        "consulta": state["mensaje"],
        "intenciones": [],
        "equipo_codigo": None,
        "fuera_de_tema": False,
        "pide_orden": False,
        "hallazgos": Overwrite([]),
        "por_nodo": Overwrite([]),
        "respuesta": "",
        "citas": [],
        "propuesta": None,
        "orden": None,
        "revision": {},
    }


def remember(state: GraphState, answer: str) -> list[dict[str, Any]]:
    turns = [
        *state.get("turnos", []),
        {"pregunta": state["mensaje"], "consulta": state.get("consulta"), "respuesta": answer},
    ]
    return turns[-MAX_TURNS_KEPT:]


def fuera_de_tema(state: GraphState, runtime: Runtime[GraphDeps]) -> dict[str, Any]:
    """Respuesta fija, sin llamar a Claude: el único costo de la pregunta es el router."""
    emitter()("texto", {"texto": OFF_TOPIC})
    return {"respuesta": OFF_TOPIC, "turnos": remember(state, OFF_TOPIC)}


# --------------------------------------------------------------- síntesis


def _fragments(state: GraphState) -> list[Fragment]:
    seen: dict[str, Fragment] = {}
    for finding in state.get("hallazgos", []):
        for raw in finding.get("fragmentos", []):
            fragment = Fragment.model_validate(raw)
            seen.setdefault(str(fragment.fragmento_id), fragment)
    return list(seen.values())


def _findings_text(state: GraphState) -> str:
    parts = []
    for finding in state.get("hallazgos", []):
        lines = [f'<hallazgo agente="{finding["agente"]}">']
        fragments = finding.get("fragmentos", [])
        if fragments:
            # Del manual van solo los fragmentos (como search_result), no las notas en prosa
            # del sub-agente: con las notas Claude parafrasea y deja de citar.
            lines.append(
                f"Se encontraron {len(fragments)} fragmentos de manual: son los resultados de "
                "búsqueda de este mensaje. Cita de ahí todo lo que digas del manual."
            )
        else:
            lines.append(finding.get("texto") or "(sin conclusión)")
        for sql in finding.get("sqls", []):
            lines.append(
                f'<consulta_sql proposito="{sql["proposito"]}">\n{sql["consulta"]}\n'
                f"</consulta_sql>\n{sql['resultado']}"
            )
        lines.append("</hallazgo>")
        parts.append("\n".join(lines))
    return "<hallazgos>\n" + ("\n\n".join(parts) or "(ninguno)") + "\n</hallazgos>"


def sintesis(state: GraphState, runtime: Runtime[GraphDeps]) -> dict[str, Any]:
    """Arma la respuesta final con los hallazgos. Los fragmentos del manual se mandan otra vez
    como `search_result`, así Claude cita con citas nativas y se validan igual que en la
    fase 4. Siempre llama a Claude (decisión de la fase): respuestas, citas y revisión quedan
    uniformes aunque haya una sola rama."""
    deps = runtime.context
    fragments = _fragments(state)
    order_note = (
        "\nEl usuario pidió una orden de trabajo: se preparará DESPUÉS de esta respuesta y una "
        "persona la aprobará. No digas que ya está creada."
        if state.get("pide_orden")
        else ""
    )
    text = "\n\n".join(
        part
        for part in (
            context_block(deps, state["mensaje"]),
            memory_block(state.get("turnos", []), deps.settings.grafo_memoria_turnos),
            _findings_text(state) + order_note,
            f"<pregunta>\n{state['mensaje']}\n</pregunta>",
        )
        if part
    )
    turn_state = TurnState(fragments={str(f.fragmento_id): f for f in fragments})
    tracker = CitationTracker(turn_state)
    loop = tool_loop(
        deps.client,
        deps.settings,
        model=deps.model,
        system=load_prompt(SYNTHESIS_PROMPT).texto,
        tools=[],
        messages=[
            {
                "role": "user",
                "content": [*[search_block(f) for f in fragments], {"type": "text", "text": text}],
            }
        ],
        context=_context(deps, state, turn_state),
        budget=deps.budget,
        max_iterations=1,
        citations=tracker,
        operation="sintesis",
        prompt_version=SYNTHESIS_PROMPT,
    )
    emit = emitter()
    result = drain(loop, emit)
    citas = [c.model_dump() for c in tracker.citas.values()]
    emit("citas", {"citas": citas})
    return {
        "respuesta": result.text,
        "citas": citas,
        "por_nodo": [
            {
                "nodo": "sintesis",
                "iteraciones": result.iterations,
                **result.total(deps.model).model_dump(),
            }
        ],
    }


def route_after_synthesis(state: GraphState) -> str:
    return "agente_ordenes" if state.get("pide_orden") else "revision_salida"


def route_after_orders(state: GraphState) -> str:
    return "aprobacion" if state.get("propuesta") else "revision_salida"


# --------------------------------------------------------------- aprobación humana


def aprobacion(state: GraphState, runtime: Runtime[GraphDeps]) -> dict[str, Any]:
    """Pausa el grafo hasta que una persona apruebe o rechace la orden propuesta.

    `interrupt()` detiene la ejecución aquí; el checkpointer ya guardó el estado. Al reanudar
    (`Command(resume=...)`) LangGraph vuelve a correr ESTE nodo desde el principio y entonces
    `interrupt()` regresa la respuesta de la persona. Por eso aquí no se llama a Claude (sería
    pagar y repetir) y el guardado es idempotente (el id viene de la propuesta).
    """
    deps = runtime.context
    proposal = state["propuesta"]
    answer = interrupt({"propuesta": proposal})
    approved = bool(answer.get("aprobado"))
    estado = "confirmada" if approved else "descartada"
    draft = deps.store.drafts.create_resolved(
        id=UUID(proposal["id"]),
        estado=estado,
        resuelto_por=answer["resuelto_por"],
        comentario=answer.get("comentario"),
        conversacion_id=UUID(proposal["conversacion_id"]),
        fuente_id=UUID(proposal["fuente_id"]),
        equipo_codigo=proposal["equipo_codigo"],
        equipo_verificado=proposal["equipo_verificado"],
        tipo=proposal["tipo"],
        descripcion=proposal["descripcion"],
        prioridad=proposal["prioridad"],
        codigo_alarma=proposal["codigo_alarma"],
        justificacion=proposal["justificacion"],
    )
    data = draft.model_dump(mode="json")
    emit = emitter()
    emit("borrador", {**data, "advertencias": proposal.get("advertencias", [])})
    if approved:
        note = (
            f"\n\nOrden {proposal['tipo']} para {proposal['equipo_codigo']} "
            f"(prioridad {proposal['prioridad']}) confirmada por {answer['resuelto_por']}."
        )
    else:
        note = (
            f"\n\nEntendido: {answer['resuelto_por']} rechazó la orden para "
            f"{proposal['equipo_codigo']}; quedó registrada como descartada."
        )
    if answer.get("comentario"):
        note += f" Comentario: {answer['comentario']}"
    emit("texto", {"texto": note})
    return {"orden": data, "respuesta": state.get("respuesta", "") + note}
