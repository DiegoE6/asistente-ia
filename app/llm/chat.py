"""Chat de mantenimiento con respuestas en streaming (Server-Sent Events).

SSE es una respuesta HTTP que no termina de golpe: el servidor va mandando eventos
(`event: texto`, `data: {...}`) por la misma conexión conforme Claude genera el texto. Así el
técnico empieza a leer en un segundo en vez de esperar toda la respuesta. Es más simple que
WebSockets porque solo va del servidor al cliente, que es justo lo que se necesita aquí.
"""

from collections.abc import Iterator
from contextlib import ExitStack
from dataclasses import dataclass
from typing import Literal

import anthropic
from fastapi import HTTPException, status
from fastapi.sse import ServerSentEvent
from pydantic import BaseModel, Field

from app.config import Settings
from app.llm.cache import cached_system
from app.llm.client import resolve_model
from app.llm.errors import REFUSAL, translate
from app.llm.prompts import CHAT_PROMPT, load_prompt
from app.observability.llm import LlmCall, llm_call


class ChatMessage(BaseModel):
    rol: Literal["user", "assistant"]
    contenido: str = Field(min_length=1)


class ChatRequest(BaseModel):
    mensajes: list[ChatMessage] = Field(
        min_length=1, description="Historial, del más viejo al nuevo"
    )
    modelo: str | None = Field(default=None, description="Si no se manda, ANTHROPIC_MODEL")


@dataclass
class OpenChat:
    """Un stream de Claude ya abierto (la petición HTTP a Anthropic ya se hizo)."""

    stack: ExitStack  # cierra el stream al terminar
    stream: anthropic.MessageStream
    model: str
    prompt_version: str
    call: LlmCall  # span y bitácora de la llamada; se cierra con el stack


def _validate(settings: Settings, request: ChatRequest) -> None:
    def reject(message: str) -> HTTPException:
        return HTTPException(status.HTTP_422_UNPROCESSABLE_CONTENT, message)

    mensajes = request.mensajes
    if len(mensajes) > settings.chat_max_mensajes:
        raise reject(
            f"La conversación tiene {len(mensajes)} mensajes; "
            f"el máximo es {settings.chat_max_mensajes}."
        )
    for position, message in enumerate(mensajes, start=1):
        if len(message.contenido) > settings.chat_max_caracteres:
            raise reject(
                f"El mensaje {position} pasa de {settings.chat_max_caracteres} caracteres."
            )
    if mensajes[0].rol != "user" or mensajes[-1].rol != "user":
        raise reject("La conversación debe empezar y terminar con un mensaje de rol 'user'.")


def open_chat(client: anthropic.Anthropic, settings: Settings, request: ChatRequest) -> OpenChat:
    """Abre el stream ANTES de responder: si la clave es inválida o hay un 429, el cliente
    recibe un error HTTP real en vez de un 200 con un evento de error."""
    model = resolve_model(settings, request.modelo)
    _validate(settings, request)
    prompt = load_prompt(CHAT_PROMPT)
    manager = client.messages.stream(
        model=model,
        max_tokens=settings.chat_max_tokens,
        system=cached_system(settings, prompt.texto),
        messages=[{"role": m.rol, "content": m.contenido} for m in request.mensajes],
        output_config={"effort": settings.anthropic_effort},
    )
    stack = ExitStack()
    # El `with` de la llamada observada se cierra con el stack: si el stream falla a la
    # mitad, la excepción pasa por él y queda en la traza y en la bitácora.
    call = stack.enter_context(llm_call(settings, model, "chat", prompt_version=prompt.version))
    try:
        # Entrar al `with` del stream es lo que manda la petición a Anthropic.
        stream = stack.enter_context(manager)
    except anthropic.AnthropicError as exc:
        stack.__exit__(type(exc), exc, exc.__traceback__)
        raise translate(exc).to_http() from exc
    return OpenChat(
        stack=stack, stream=stream, model=model, prompt_version=prompt.version, call=call
    )


def chat_events(settings: Settings, chat: OpenChat) -> Iterator[ServerSentEvent]:
    """Eventos: `texto` (fragmentos), `uso` (al final) y `error` (si algo falla a la mitad).

    Los bloques de razonamiento (thinking) no se mandan: `text_stream` solo trae el texto.
    """
    try:
        for fragment in chat.stream.text_stream:
            yield ServerSentEvent(event="texto", data={"texto": fragment})
        final = chat.stream.get_final_message()
        if final.stop_reason == "refusal":
            yield ServerSentEvent(
                event="error", data={"codigo": REFUSAL.codigo, "mensaje": REFUSAL.mensaje}
            )
        uso = chat.call.finish(final.usage, final.stop_reason)
        yield ServerSentEvent(
            event="uso",
            data={
                "uso": uso.model_dump(),
                "prompt_version": chat.prompt_version,
                "stop_reason": final.stop_reason,
                "truncado": final.stop_reason == "max_tokens",
            },
        )
    except anthropic.AnthropicError as exc:
        chat.stack.__exit__(type(exc), exc, exc.__traceback__)  # el error queda en la traza
        error = translate(exc)
        yield ServerSentEvent(
            event="error", data={"codigo": error.codigo, "mensaje": error.mensaje}
        )
    finally:
        chat.stack.close()
