"""Cliente falso con la misma forma que `anthropic.Anthropic` (solo lo que usa la app).

Devuelve mensajes y streams simulados con los tipos reales del SDK, y puede lanzar los
errores reales del SDK. Así las pruebas cubren la traducción de errores y el cálculo de
costo sin llamar a la API ni gastar créditos.
"""

from dataclasses import dataclass, field

import anthropic
import httpx2
from anthropic.types import Message

API_URL = "https://api.anthropic.com/v1/messages"


def make_message(
    text: str,
    *,
    stop_reason: str = "end_turn",
    input_tokens: int = 1000,
    output_tokens: int = 200,
    model: str = "claude-haiku-5-5",
) -> Message:
    return Message.model_validate(
        {
            "id": "msg_prueba",
            "type": "message",
            "role": "assistant",
            "model": model,
            "content": [{"type": "text", "text": text}] if text else [],
            "stop_reason": stop_reason,
            "stop_sequence": None,
            "usage": {"input_tokens": input_tokens, "output_tokens": output_tokens},
        }
    )


def make_cited_message(blocks: list[tuple[str, list[tuple[int, str]]]]) -> Message:
    """Respuesta con citas: [(texto, [(search_result_index, source), ...]), ...]."""
    content = [
        {
            "type": "text",
            "text": text,
            "citations": [
                {
                    "type": "search_result_location",
                    "cited_text": "texto citado",
                    "search_result_index": index,
                    "source": source,
                    "title": None,
                    "start_block_index": 0,
                    "end_block_index": 1,
                }
                for index, source in citations
            ]
            or None,
        }
        for text, citations in blocks
    ]
    return Message.model_validate({**make_message("x").model_dump(), "content": content})


def api_error(cls: type[anthropic.APIStatusError], status: int, error_type: str):
    """Un error real del SDK, como lo lanzaría ante esa respuesta HTTP."""
    body = {"type": "error", "error": {"type": error_type, "message": "simulado"}}
    response = httpx2.Response(status, json=body, request=httpx2.Request("POST", API_URL))
    return cls("simulado", response=response, body=body)


def timeout_error() -> anthropic.APITimeoutError:
    return anthropic.APITimeoutError(request=httpx2.Request("POST", API_URL))


@dataclass
class StreamScript:
    """Qué hace un stream simulado."""

    fragments: list[str] = field(default_factory=list)
    final: Message | None = None
    error_on_open: Exception | None = None  # falla al abrir (antes de responder)
    error_after: int | None = None  # falla después de mandar este número de fragmentos
    error_mid: Exception | None = None


class FakeStream:
    def __init__(self, script: StreamScript) -> None:
        self.script = script

    @property
    def text_stream(self):
        for index, fragment in enumerate(self.script.fragments):
            if self.script.error_after is not None and index == self.script.error_after:
                raise self.script.error_mid
            yield fragment

    def get_final_message(self) -> Message:
        return self.script.final or make_message("".join(self.script.fragments))


class FakeStreamManager:
    def __init__(self, script: StreamScript, owner: "FakeMessages") -> None:
        self.script = script
        self.owner = owner

    def __enter__(self) -> FakeStream:
        if self.script.error_on_open is not None:
            raise self.script.error_on_open
        return FakeStream(self.script)

    def __exit__(self, *exc_info) -> None:
        self.owner.closed_streams += 1


class FakeMessages:
    def __init__(self) -> None:
        self.responses: list[Message | Exception] = []
        self.streams: list[StreamScript] = []
        self.calls: list[dict] = []
        self.closed_streams = 0

    def create(self, **kwargs) -> Message:
        self.calls.append(kwargs)
        item = self.responses.pop(0)
        if isinstance(item, Exception):
            raise item
        return item

    def stream(self, **kwargs) -> FakeStreamManager:
        self.calls.append(kwargs)
        return FakeStreamManager(self.streams.pop(0), self)


class FakeAnthropic:
    def __init__(self) -> None:
        self.messages = FakeMessages()
