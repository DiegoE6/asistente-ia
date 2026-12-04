"""Endpoint del chat de mantenimiento (streaming con Server-Sent Events)."""

from collections.abc import Iterator
from typing import Annotated

from fastapi import APIRouter, Depends
from fastapi.sse import EventSourceResponse, ServerSentEvent

from app.dependencies import SettingsDep
from app.llm.chat import ChatRequest, OpenChat, chat_events, open_chat
from app.llm.client import LLMClientDep
from app.observability.context import annotate

router = APIRouter(prefix="/v1", tags=["chat"])


def _open_chat(request: ChatRequest, settings: SettingsDep, client: LLMClientDep) -> OpenChat:
    """Como dependencia corre ANTES de empezar la respuesta, así sus errores son HTTP reales."""
    annotate(pregunta=request.mensajes[-1].contenido if request.mensajes else None)
    return open_chat(client, settings, request)


@router.post("/chat", response_class=EventSourceResponse)
def chat(
    opened: Annotated[OpenChat, Depends(_open_chat)], settings: SettingsDep
) -> Iterator[ServerSentEvent]:
    """Chat de mantenimiento. Responde con eventos SSE:

    - `texto`: un fragmento de la respuesta, `{"texto": "..."}`;
    - `uso`: al final, tokens, costo, versión del prompt y si se cortó por longitud;
    - `error`: si algo falla a la mitad, `{"codigo": "...", "mensaje": "..."}`.

    La conversación no se guarda: manda el historial completo en cada petición.
    """
    yield from chat_events(settings, opened)
