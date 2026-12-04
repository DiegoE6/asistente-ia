"""La evidencia completa de un caso: TODO lo que el agente recuperó, lo haya citado o no.

En la fase 7 el juez solo veía los fragmentos citados (evento `citas`) y la muestra del SQL
(evento `sql`, 20 filas). Si el agente usó un fragmento sin citarlo, el juez lo tomaba como
inventado (C01, C03 y C09 de la calibración). El stream no trae lo demás, así que se lee de
`asistente_test` después del turno (solo lectura):

- v1: los mensajes guardados de la conversación (tabla `mensajes`), que traen los bloques
  `search_result` y los `<resultado_sql>` tal como los vio el modelo.
- v2: el estado final del grafo en el checkpointer (`hallazgos` con sus fragmentos y SQL).
"""

from typing import Any
from uuid import UUID

from langgraph.checkpoint.postgres import PostgresSaver

from app.agent.memory import ConversationRepository
from app.db import connect
from app.graph.checkpoint import connect_checkpointer
from app.graph.stream import compile_graph, thread_config


def conversation_id(record: dict) -> str | None:
    """El id de la conversación, del evento `uso` del último turno que lo trae."""
    for turn in reversed(record["turnos"]):
        for event, data in turn["eventos"]:
            if event == "uso" and data.get("conversacion_id"):
                return data["conversacion_id"]
    return None


def _add_fragment(fragments: dict[str, dict], block: dict) -> None:
    text = "".join(c.get("text", "") for c in block.get("content", []))
    fragments.setdefault(block["source"], {"titulo": block.get("title", ""), "texto": text})


def from_messages(messages: list[dict[str, Any]]) -> dict[str, list[dict]]:
    """Fragmentos (sin repetir) y consultas SQL exitosas de una lista de mensajes de la API."""
    fragments: dict[str, dict] = {}
    sqls: list[dict] = []
    calls: dict[str, dict] = {}
    for message in messages:
        if not isinstance(message["content"], list):
            continue
        for block in message["content"]:
            kind = block.get("type")
            if kind == "tool_use":
                calls[block["id"]] = block
            elif kind == "search_result":
                _add_fragment(fragments, block)
            elif kind == "tool_result":
                inner = block.get("content")
                if isinstance(inner, list):
                    for item in inner:
                        if item.get("type") == "search_result":
                            _add_fragment(fragments, item)
                    continue
                call = calls.get(block.get("tool_use_id", ""), {})
                if call.get("name") == "consultar_historial" and not block.get("is_error"):
                    sqls.append({"consulta": call["input"].get("sql", ""), "resultado": str(inner)})
    return {"fragmentos": [{"id": k, **v} for k, v in fragments.items()], "sqls": sqls}


def from_findings(findings: list[dict[str, Any]]) -> dict[str, list[dict]]:
    """Lo mismo, de los `hallazgos` del estado de v2."""
    fragments: dict[str, dict] = {}
    sqls: list[dict] = []
    for finding in findings:
        for raw in finding.get("fragmentos", []):
            title = f"{raw.get('equipo_modelo') or raw.get('manual')} · pág. {raw.get('pagina')}"
            if raw.get("seccion"):
                title += f" · {raw['seccion']}"
            fragments.setdefault(
                str(raw["fragmento_id"]), {"titulo": title, "texto": raw.get("texto", "")}
            )
        sqls += [{"consulta": s["consulta"], "resultado": s["resultado"]} for s in finding["sqls"]]
    return {"fragmentos": [{"id": k, **v} for k, v in fragments.items()], "sqls": sqls}


def collect(database_url: str, record: dict) -> dict[str, list[dict]] | None:
    """La evidencia del caso, leída de asistente_test. None si no hay conversación."""
    found = conversation_id(record)
    if found is None:
        return None
    if record["objetivo"] == "v1":
        with connect(database_url) as conn:
            messages = ConversationRepository(conn).messages(UUID(found))
        return from_messages([m.to_api() for m in messages])
    with connect_checkpointer(database_url) as conn:
        snapshot = compile_graph(PostgresSaver(conn)).get_state(thread_config(found))
    return from_findings(snapshot.values.get("hallazgos", []))
