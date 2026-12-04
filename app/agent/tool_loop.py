"""El núcleo del ciclo de tool use, compartido por el agente de la fase 4 (`/v1/agente`) y por
los sub-agentes del grafo de la fase 5 (`/v2/agente`).

Hace una cosa: llamar a Claude, ejecutar las herramientas que pida (solo las de su lista) y
repetir hasta que termine o se llegue a un límite (iteraciones, presupuesto, longitud). No
sabe nada de HTTP ni de Postgres: lo que pasa lo reporta como eventos `(nombre, datos)` y,
si se le da `save`, entrega cada mensaje para guardarlo.

Es un generador: quien lo usa recorre los eventos con `yield from` (o un `for`) y al final
recibe el `LoopResult` que la función regresa con `return`.
"""

import logging
import threading
from collections.abc import Callable, Generator
from dataclasses import dataclass, field
from typing import Any

import anthropic
from anthropic.types import Message
from pydantic import BaseModel

from app.agent.memory import strip_all_thinking
from app.agent.tools.base import Tool, ToolContext, TurnState
from app.config import Settings
from app.llm.costs import Uso, add_usage
from app.llm.errors import REFUSAL, translate
from app.observability.llm import llm_call

logger = logging.getLogger(__name__)

Event = tuple[str, dict[str, Any]]


# --------------------------------------------------------------- presupuesto


class Budget:
    """Gasto en USD de una pregunta. Con `Lock` porque en el grafo varios sub-agentes corren
    en hilos al mismo tiempo y suman al mismo presupuesto."""

    def __init__(self, limit_usd: float, spent_usd: float = 0.0) -> None:
        self.limit_usd = limit_usd
        self._spent = spent_usd
        self._lock = threading.Lock()

    def add(self, cost_usd: float) -> None:
        with self._lock:
            self._spent += cost_usd

    @property
    def spent(self) -> float:
        with self._lock:
            return self._spent

    def exhausted(self) -> bool:
        return self.spent >= self.limit_usd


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

    `search_result_index` cuenta TODOS los bloques search_result de la petición, en orden: los
    que van sueltos en un mensaje del usuario y los que van dentro de un tool_result. Una cita
    vale solo si ese índice existe y su `source` coincide.
    """

    state: TurnState
    blocks: list[dict[str, Any]] = field(default_factory=list)
    citas: dict[str, AgentCita] = field(default_factory=dict)

    def refresh(self, messages: list[dict[str, Any]]) -> None:
        blocks: list[dict[str, Any]] = []
        for message in messages:
            if message["role"] != "user" or not isinstance(message["content"], list):
                continue
            for block in message["content"]:
                if block.get("type") == "search_result":
                    blocks.append(block)
                elif block.get("type") == "tool_result" and isinstance(block.get("content"), list):
                    blocks += [b for b in block["content"] if b.get("type") == "search_result"]
        self.blocks = blocks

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


# --------------------------------------------------------------- llamada a Claude


def _is_thinking_error(exc: anthropic.AnthropicError) -> bool:
    return isinstance(exc, anthropic.BadRequestError) and "thinking" in str(exc).lower()


def call_claude(
    client: anthropic.Anthropic,
    settings: Settings,
    *,
    model: str,
    system: str,
    tools: list[Tool],
    messages: list[dict[str, Any]],
    citations: CitationTracker | None,
    stream_text: bool,
    cache: bool = False,
) -> Generator[Event, None, Message]:
    """Una llamada a Claude en streaming; devuelve el mensaje final. Con `stream_text` manda
    `texto` conforme llega (y las marcas de cita al cerrar cada bloque). Plan B: si la API
    rechaza un bloque thinking del historial, se quitan todos y se reintenta una vez.

    Con `cache` (prompt caching, fase 8) van dos marcas `cache_control`:
    - al final del system: el prefijo herramientas + system es igual en todas las preguntas,
      así que se comparte entre conversaciones (si pasa del mínimo de 512 tokens);
    - la automática de nivel superior, en el último bloque: cada iteración del ciclo reenvía
      todo el historial, y así la siguiente lo lee de la caché (0.1x) en vez de pagarlo entero.
    """
    extra: dict[str, Any] = {"tools": [t.definition() for t in tools]} if tools else {}
    system_param: str | list[dict[str, Any]] = system
    if cache:
        system_param = [{"type": "text", "text": system, "cache_control": {"type": "ephemeral"}}]
        extra["cache_control"] = {"type": "ephemeral"}
    for attempt in range(2):
        payload = messages if attempt == 0 else strip_all_thinking(messages)
        if citations is not None:
            citations.refresh(payload)
        try:
            with client.messages.stream(
                model=model,
                max_tokens=settings.agente_max_tokens,
                system=system_param,
                messages=payload,
                output_config={"effort": settings.anthropic_effort},
                **extra,
            ) as stream:
                for event in stream:
                    if not stream_text:
                        continue
                    if event.type == "text":
                        yield ("texto", {"texto": event.text})
                    elif (
                        event.type == "content_block_stop"
                        and event.content_block.type == "text"
                        and citations is not None
                    ):
                        marks = citations.markers(event.content_block)
                        if marks:
                            yield ("texto", {"texto": marks})
                return stream.get_final_message()
        except anthropic.AnthropicError as exc:
            if attempt == 0 and _is_thinking_error(exc):
                logger.warning("La API rechazó un bloque thinking; se reintenta sin thinking")
                continue
            raise
    raise RuntimeError("inalcanzable")


def dump_content(message: Message) -> list[dict[str, Any]]:
    content = [block.model_dump(mode="json", exclude_none=True) for block in message.content]
    return content or [{"type": "text", "text": "(sin texto)"}]


# --------------------------------------------------------------- el ciclo


@dataclass
class LoopResult:
    stop_reason: str
    iterations: int
    usages: list[Uso]
    messages: list[dict[str, Any]]  # el historial completo del ciclo (para sacar evidencia)
    text: str  # el texto que produjo Claude (con marcas de cita si se pidieron)
    models: list[str] = field(default_factory=list)  # el modelo de cada llamada (routing)

    def total(self, model: str) -> Uso:
        if self.usages:
            return add_usage(model, self.usages)
        return Uso(modelo=model, tokens_entrada=0, tokens_salida=0, costo_usd=0.0)


def _noop_save(role: str, content: list[dict[str, Any]], uso: Uso | None = None) -> None:
    return None


def tool_loop(
    client: anthropic.Anthropic,
    settings: Settings,
    *,
    model: str,
    system: str,
    tools: list[Tool],
    messages: list[dict[str, Any]],
    context: ToolContext,
    budget: Budget,
    max_iterations: int,
    citations: CitationTracker | None = None,
    stream_text: bool = True,
    save: Callable[..., None] = _noop_save,
    operation: str = "agente",
    prompt_version: str | None = None,
    route_model: Callable[[set[str]], str] | None = None,
) -> Generator[Event, None, LoopResult]:
    """Corre el ciclo sobre `messages` (que ya trae el mensaje del usuario). Solo ejecuta las
    herramientas de `tools` (mínimo privilegio): si Claude pide otra, recibe un error.

    `route_model` (routing, fase 8): recibe los nombres de las herramientas usadas hasta ahora
    y regresa el modelo de la siguiente llamada. Si cambia de modelo, se quitan los bloques
    thinking del historial que se manda: van ligados al modelo que los generó.

    Si se detiene con herramientas pendientes (límite, presupuesto, longitud), agrega un
    tool_result de error y un texto del asistente, para que el historial siga siendo válido.
    """
    by_name = {tool.name: tool for tool in tools}
    usages: list[Uso] = []
    texts: list[str] = []
    stop_reason = "end_turn"
    iterations = 0
    used_tools: set[str] = set()
    models_used: list[str] = []

    def emit_text(text: str) -> Event:
        texts.append(text)
        return ("texto", {"texto": text})

    def stop_with_note(note: str, pending: list[Any]) -> Generator[Event, None, None]:
        if pending:
            results = [
                {"type": "tool_result", "tool_use_id": b.id, "content": note, "is_error": True}
                for b in pending
            ]
            save("user", results)
            messages.append({"role": "user", "content": results})
        text = f"\n\n({note})"
        content = [{"type": "text", "text": text.strip()}]
        save("assistant", content)
        messages.append({"role": "assistant", "content": content})
        if stream_text:
            yield emit_text(text)
        else:
            texts.append(text)

    try:
        while True:
            iterations += 1
            current = route_model(used_tools) if route_model else model
            switched = bool(models_used) and current != models_used[-1]
            models_used.append(current)
            with llm_call(
                settings,
                current,
                operation,
                prompt_version=prompt_version,
                iteration=iterations,
            ) as observed:
                call = call_claude(
                    client,
                    settings,
                    model=current,
                    system=system,
                    tools=tools,
                    messages=strip_all_thinking(messages) if switched else messages,
                    citations=citations,
                    stream_text=stream_text,
                    cache=settings.prompt_cache,
                )
                final = yield from _collect_text(call, texts)
                uso = observed.finish(final.usage, final.stop_reason)
            usages.append(uso)
            budget.add(uso.costo_usd)
            content = dump_content(final)
            save("assistant", content, uso)
            messages.append({"role": "assistant", "content": content})
            if not stream_text:
                texts += [b.text for b in final.content if b.type == "text"]
            stop_reason = final.stop_reason or "end_turn"

            if final.stop_reason == "refusal":
                yield ("error", {"codigo": REFUSAL.codigo, "mensaje": REFUSAL.mensaje})
                break
            tool_uses = [block for block in final.content if block.type == "tool_use"]
            if not tool_uses:
                break
            if final.stop_reason != "tool_use":  # p. ej. max_tokens a media herramienta
                yield from stop_with_note(
                    "Me detuve: la respuesta se cortó por longitud.", tool_uses
                )
                break
            if iterations >= max_iterations:
                stop_reason = "limite_iteraciones"
                yield from stop_with_note(
                    f"Me detuve: llegué al límite de {max_iterations} pasos "
                    "para esta pregunta. Respondo con lo que encontré hasta ahora.",
                    tool_uses,
                )
                break
            if budget.exhausted():
                stop_reason = "presupuesto"
                yield from stop_with_note(
                    f"Me detuve: esta pregunta llegó al presupuesto de {budget.limit_usd} USD.",
                    tool_uses,
                )
                break

            used_tools |= {block.name for block in tool_uses}
            results = []
            for block in tool_uses:
                yield (
                    "herramienta",
                    {"id": block.id, "nombre": block.name, "entrada": block.input},
                )
                tool = by_name.get(block.name)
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
                yield (
                    "resultado",
                    {"id": block.id, "nombre": block.name, "resumen": summary, "error": is_error},
                )
                yield from extra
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
        yield ("error", {"codigo": error.codigo, "mensaje": error.mensaje})
        if messages[-1]["role"] == "user":  # que el historial no quede esperando respuesta
            content = [{"type": "text", "text": f"(No pude responder: {error.mensaje})"}]
            save("assistant", content)
            messages.append({"role": "assistant", "content": content})

    return LoopResult(
        stop_reason, iterations, usages, messages, "".join(texts).strip(), models_used
    )


def _collect_text(
    call: Generator[Event, None, Message], texts: list[str]
) -> Generator[Event, None, Message]:
    """Pasa los eventos de una llamada y va guardando el texto que se manda."""
    while True:
        try:
            event = next(call)
        except StopIteration as stop:
            return stop.value
        if event[0] == "texto":
            texts.append(event[1]["texto"])
        yield event


def drain(loop: Generator[Event, None, LoopResult], emit: Callable[[str, dict], None]):
    """Corre un generador de eventos mandando cada uno a `emit`; devuelve su resultado."""
    while True:
        try:
            name, data = next(loop)
        except StopIteration as stop:
            return stop.value
        emit(name, data)
