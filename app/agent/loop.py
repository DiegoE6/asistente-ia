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
from dataclasses import dataclass, field
from datetime import date
from pathlib import Path
from typing import Any

import anthropic
from anthropic.types import Message
from fastapi.sse import ServerSentEvent
from pydantic import BaseModel

from app.agent.memory import Conversation, build_history, strip_all_thinking
from app.agent.tools import TOOLS, TOOLS_BY_NAME, ToolContext, TurnState
from app.config import Settings
from app.llm.costs import Uso, add_usage, calculate_usage
from app.llm.errors import REFUSAL, translate
from app.llm.prompts import AGENT_PROMPT, load_prompt
from app.rag.embeddings import Embedder, Reranker
from app.sources.repository import Source

logger = logging.getLogger(__name__)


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


# --------------------------------------------------------------- citas


class AgentCita(BaseModel):
    numero: int  # el [n] que aparece en el texto
    fragmento_id: str
    titulo: str  # "HX-90 · pág. 6 · ..." tal como se mandó a Claude
    manual: str | None = None
    manual_id: str | None = None
    pagina: int | None = None
    seccion: str | None = None
    texto_citado: str


@dataclass
class CitationTracker:
    """Valida las citas y les asigna número.

    `search_result_index` cuenta TODOS los bloques search_result de la petición, en orden (de
    todos los mensajes). Una cita vale solo si ese índice existe y su `source` coincide.
    """

    state: TurnState
    blocks: list[dict[str, Any]] = field(default_factory=list)  # search_result de la petición
    citas: dict[str, AgentCita] = field(default_factory=dict)

    def refresh(self, messages: list[dict[str, Any]]) -> None:
        self.blocks = [
            inner
            for message in messages
            if message["role"] == "user" and isinstance(message["content"], list)
            for block in message["content"]
            if block.get("type") == "tool_result" and isinstance(block.get("content"), list)
            for inner in block["content"]
            if inner.get("type") == "search_result"
        ]

    def markers(self, block: Any) -> str:
        numbers: list[int] = []
        for citation in getattr(block, "citations", None) or []:
            index = getattr(citation, "search_result_index", -1)
            sent = self.blocks[index] if 0 <= index < len(self.blocks) else None
            if (
                citation.type != "search_result_location"
                or sent is None
                or sent["source"] != citation.source
            ):
                logger.warning("Cita descartada: no apunta a un fragmento enviado")
                continue
            cita = self.citas.get(citation.source)
            if cita is None:
                fragment = self.state.fragments.get(citation.source)
                cita = AgentCita(
                    numero=len(self.citas) + 1,
                    fragmento_id=citation.source,
                    titulo=sent.get("title") or "",
                    manual=fragment.manual if fragment else None,
                    manual_id=str(fragment.manual_id) if fragment else None,
                    pagina=fragment.pagina if fragment else None,
                    seccion=fragment.seccion if fragment else None,
                    texto_citado=citation.cited_text,
                )
                self.citas[citation.source] = cita
            if cita.numero not in numbers:
                numbers.append(cita.numero)
        return " " + "".join(f"[{n}]" for n in numbers) if numbers else ""


# --------------------------------------------------------------- el ciclo


def _event(name: str, data: dict[str, Any]) -> ServerSentEvent:
    return ServerSentEvent(event=name, data=data)


def _user_content(turn: AgentTurn, today: date) -> list[dict[str, Any]]:
    """El <contexto> va en el mensaje del usuario y no en el system prompt: así el system
    prompt no cambia entre turnos (ver la estrategia de memoria en memory.py)."""
    context = (
        f"<contexto>\nFecha de hoy: {today.isoformat()}\n"
        f"Base activa: {turn.source.nombre}\n</contexto>"
    )
    return [{"type": "text", "text": context}, {"type": "text", "text": turn.message}]


def _is_thinking_error(exc: anthropic.AnthropicError) -> bool:
    return isinstance(exc, anthropic.BadRequestError) and "thinking" in str(exc).lower()


def _call_claude(
    client: anthropic.Anthropic,
    settings: Settings,
    turn: AgentTurn,
    system: str,
    messages: list[dict[str, Any]],
    citations: CitationTracker,
) -> Iterator[ServerSentEvent]:
    """Una llamada a Claude en streaming. Manda `texto` conforme llega y devuelve el mensaje
    final. Plan B: si la API rechaza un bloque thinking del historial, se quitan todos los
    thinking y se reintenta una vez."""
    attempts = [messages, None]
    for attempt, payload in enumerate(attempts):
        if payload is None:
            payload = strip_all_thinking(messages)
        citations.refresh(payload)
        try:
            with client.messages.stream(
                model=turn.model,
                max_tokens=settings.agente_max_tokens,
                system=system,
                tools=[tool.definition() for tool in TOOLS],
                messages=payload,
                output_config={"effort": settings.anthropic_effort},
            ) as stream:
                for event in stream:
                    if event.type == "text":
                        yield _event("texto", {"texto": event.text})
                    elif event.type == "content_block_stop" and event.content_block.type == "text":
                        marks = citations.markers(event.content_block)
                        if marks:
                            yield _event("texto", {"texto": marks})
                return stream.get_final_message()
        except anthropic.AnthropicError as exc:
            if attempt == 0 and _is_thinking_error(exc):
                logger.warning("La API rechazó un bloque thinking; se reintenta sin thinking")
                continue
            raise
    raise RuntimeError("inalcanzable")


def _dump_content(message: Message) -> list[dict[str, Any]]:
    content = [block.model_dump(mode="json", exclude_none=True) for block in message.content]
    return content or [{"type": "text", "text": "(sin texto)"}]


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

    def save(role: str, content: list[dict[str, Any]], uso: Uso | None = None) -> None:
        conversations.append(
            conversation_id, role, content, uso.model_dump() if uso is not None else None
        )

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
    usages: list[Uso] = []
    stop_reason = "end_turn"
    iterations = 0

    def stop_with_note(note: str, pending: list[Any]) -> Iterator[ServerSentEvent]:
        """Cierra el turno dejando el historial válido: tool_result de error para cada
        herramienta pendiente y un texto del asistente que explica por qué se detuvo."""
        if pending:
            results = [
                {"type": "tool_result", "tool_use_id": b.id, "content": note, "is_error": True}
                for b in pending
            ]
            save("user", results)
        text = f"\n\n({note})"
        save("assistant", [{"type": "text", "text": text.strip()}])
        yield _event("texto", {"texto": text})

    try:
        while True:
            iterations += 1
            final = yield from _call_claude(
                client, settings, turn, prompt.texto, messages, citations
            )
            uso = calculate_usage(settings, turn.model, final.usage, "agente")
            usages.append(uso)
            content = _dump_content(final)
            save("assistant", content, uso)
            messages.append({"role": "assistant", "content": content})
            stop_reason = final.stop_reason or "end_turn"

            if final.stop_reason == "refusal":
                yield _event("error", {"codigo": REFUSAL.codigo, "mensaje": REFUSAL.mensaje})
                break
            tool_uses = [block for block in final.content if block.type == "tool_use"]
            if not tool_uses:
                break
            if final.stop_reason != "tool_use":  # p. ej. max_tokens a media herramienta
                yield from stop_with_note(
                    "Me detuve: la respuesta se cortó por longitud.", tool_uses
                )
                break
            spent = sum(u.costo_usd for u in usages)
            if iterations >= settings.agente_max_iteraciones:
                stop_reason = "limite_iteraciones"
                yield from stop_with_note(
                    f"Me detuve: llegué al límite de {settings.agente_max_iteraciones} pasos "
                    "para esta pregunta. Respondo con lo que encontré hasta ahora.",
                    tool_uses,
                )
                break
            if spent >= settings.agente_presupuesto_usd:
                stop_reason = "presupuesto"
                yield from stop_with_note(
                    f"Me detuve: esta pregunta llegó al presupuesto de "
                    f"{settings.agente_presupuesto_usd} USD.",
                    tool_uses,
                )
                break

            results = []
            for block in tool_uses:
                yield _event(
                    "herramienta", {"id": block.id, "nombre": block.name, "entrada": block.input}
                )
                tool = TOOLS_BY_NAME.get(block.name)
                if tool is None:
                    outcome_content, summary, is_error, extra = (
                        f"No existe la herramienta {block.name}.",
                        "herramienta desconocida",
                        True,
                        [],
                    )
                else:
                    outcome = tool.execute(block.input, context)
                    outcome_content, summary, is_error, extra = (
                        outcome.content,
                        outcome.summary,
                        outcome.is_error,
                        outcome.events,
                    )
                yield _event(
                    "resultado",
                    {"id": block.id, "nombre": block.name, "resumen": summary, "error": is_error},
                )
                for name, data in extra:
                    yield _event(name, data)
                result: dict[str, Any] = {
                    "type": "tool_result",
                    "tool_use_id": block.id,
                    "content": outcome_content,
                }
                if is_error:
                    result["is_error"] = True
                results.append(result)
            save("user", results)
            messages.append({"role": "user", "content": results})
    except anthropic.AnthropicError as exc:
        error = translate(exc)
        stop_reason = "error"
        yield _event("error", {"codigo": error.codigo, "mensaje": error.mensaje})
        if messages[-1]["role"] == "user":  # que el historial no quede esperando respuesta
            save("assistant", [{"type": "text", "text": f"(No pude responder: {error.mensaje})"}])

    total = (
        add_usage(turn.model, usages)
        if usages
        else Uso(modelo=turn.model, tokens_entrada=0, tokens_salida=0, costo_usd=0.0)
    )
    yield _event("citas", {"citas": [c.model_dump() for c in citations.citas.values()]})
    yield _event(
        "uso",
        {
            "uso": total.model_dump(),
            "iteraciones": iterations,
            "conversacion_id": str(conversation_id),
            "prompt_version": prompt.version,
            "stop_reason": stop_reason,
            "turnos_recortados": dropped,
        },
    )
    logger.info(
        "Agente: conversacion=%s iteraciones=%d costo_usd=%.6f stop=%s",
        conversation_id,
        iterations,
        total.costo_usd,
        stop_reason,
    )
