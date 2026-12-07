"""Fakes del agente: un Claude con guion y repositorios en memoria (sin API ni Postgres).

El guion es una lista: cada elemento es la respuesta de una llamada a Claude, en orden. Puede
ser un `Message`, una excepción del SDK o una función que recibe los argumentos de la llamada
y devuelve el `Message` (útil para citar fragmentos cuyo id no se conoce de antemano).
"""

import copy
from collections.abc import Callable
from datetime import UTC, datetime, timedelta
from types import SimpleNamespace
from typing import Any
from uuid import UUID, uuid4

from anthropic.types import Message

from app.agent.drafts import DraftOrder
from app.agent.loop import AgentStore
from app.agent.memory import Conversation, StoredMessage


def text(value: str, citations: list[tuple[int, str]] | None = None) -> dict:
    """Bloque de texto; `citations` = [(search_result_index, source), ...]."""
    block: dict[str, Any] = {"type": "text", "text": value}
    if citations:
        block["citations"] = [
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
    return block


def tool(name: str, payload: dict, tool_id: str | None = None) -> dict:
    return {
        "type": "tool_use",
        "id": tool_id or f"toolu_{uuid4().hex[:8]}",
        "name": name,
        "input": payload,
    }


def thinking(value: str = "pensando") -> dict:
    return {"type": "thinking", "thinking": value, "signature": "firma"}


def reply(
    *blocks: dict,
    stop_reason: str | None = None,
    input_tokens: int = 1000,
    output_tokens: int = 200,
) -> Message:
    if stop_reason is None:
        stop_reason = "tool_use" if any(b["type"] == "tool_use" for b in blocks) else "end_turn"
    return Message.model_validate(
        {
            "id": f"msg_{uuid4().hex[:8]}",
            "type": "message",
            "role": "assistant",
            "model": "claude-haiku-5-5",
            "content": list(blocks),
            "stop_reason": stop_reason,
            "stop_sequence": None,
            "usage": {"input_tokens": input_tokens, "output_tokens": output_tokens},
        }
    )


Step = Message | Exception | Callable[[dict], Message]


class FakeAgentStream:
    """Se recorre como el stream real: eventos `text` y `content_block_stop`."""

    def __init__(self, final: Message) -> None:
        self.final = final

    def __iter__(self):
        for block in self.final.content:
            if block.type == "text":
                yield SimpleNamespace(type="text", text=block.text)
            yield SimpleNamespace(type="content_block_stop", content_block=block)

    def get_final_message(self) -> Message:
        return self.final


class FakeAgentStreamManager:
    def __init__(self, owner: "FakeAgentMessages", kwargs: dict) -> None:
        self.owner = owner
        self.kwargs = kwargs

    def __enter__(self) -> FakeAgentStream:
        if not self.owner.script:
            raise AssertionError("El guion de Claude se acabó: hubo más llamadas de las esperadas")
        step = self.owner.script.pop(0)
        if isinstance(step, Exception):
            raise step
        final = step(self.kwargs) if callable(step) else step
        return FakeAgentStream(final)

    def __exit__(self, *exc_info) -> None:
        self.owner.closed_streams += 1


class FakeAgentMessages:
    def __init__(self) -> None:
        self.script: list[Step] = []
        self.calls: list[dict] = []
        self.closed_streams = 0

    def stream(self, **kwargs) -> FakeAgentStreamManager:
        # Copia profunda: el ciclo sigue agregando mensajes a la misma lista después.
        snapshot = copy.deepcopy(kwargs)
        self.calls.append(snapshot)
        return FakeAgentStreamManager(self, snapshot)


class FakeAgentClient:
    def __init__(self) -> None:
        self.messages = FakeAgentMessages()


# --------------------------------------------------------------- repositorios en memoria


class FakeConversationRepository:
    def __init__(self) -> None:
        self.items: dict[UUID, Conversation] = {}
        self.stored: dict[UUID, list[StoredMessage]] = {}

    def create(self, fuente_id: UUID | None, prompt_version: str) -> Conversation:
        conversation = Conversation(
            id=uuid4(),
            fuente_id=fuente_id,
            prompt_version=prompt_version,
            creado_en=datetime.now(UTC),
        )
        self.items[conversation.id] = conversation
        self.stored[conversation.id] = []
        return conversation

    def get(self, conversation_id: UUID) -> Conversation | None:
        return self.items.get(conversation_id)

    def messages(self, conversation_id: UUID) -> list[StoredMessage]:
        return list(self.stored.get(conversation_id, []))

    def append(self, conversation_id, rol, contenido, uso=None) -> int:
        stored = self.stored[conversation_id]
        orden = len(stored) + 1
        stored.append(
            StoredMessage(
                orden=orden,
                rol=rol,
                contenido=copy.deepcopy(contenido),
                uso=uso,
                creado_en=datetime.now(UTC),
            )
        )
        return orden

    def summaries(self, limit: int, offset: int) -> list[dict]:
        rows = []
        for conversation in self.items.values():
            stored = self.stored[conversation.id]
            users = [m for m in stored if m.rol == "user"]
            if not users:
                continue
            rows.append(
                {
                    **conversation.model_dump(),
                    "fuente_nombre": None,
                    "actualizado_en": stored[-1].creado_en,
                    "primer_mensaje": users[0].contenido,
                }
            )
        rows.sort(key=lambda r: r["actualizado_en"], reverse=True)
        return rows[offset : offset + limit]

    def awaiting_answer(self, prompt_version, limit, conversation_id=None) -> list[dict]:
        rows = []
        for conversation in self.items.values():
            stored = self.stored[conversation.id]
            if conversation.prompt_version != prompt_version or not stored:
                continue
            if conversation_id is not None and conversation.id != conversation_id:
                continue
            if stored[-1].rol == "user":
                rows.append(
                    {
                        "id": conversation.id,
                        "fuente_id": conversation.fuente_id,
                        "fuente_nombre": None,
                        "ultimo_mensaje": stored[-1].contenido,
                        "creado_en": stored[-1].creado_en,
                    }
                )
        rows.sort(key=lambda r: r["creado_en"], reverse=True)
        return rows[:limit]


class FakeDraftRepository:
    def __init__(self) -> None:
        self.items: dict[UUID, DraftOrder] = {}
        # Fase 10: reloj reemplazable para probar la ventana del anti-ruido.
        self.clock: Callable[[], datetime] = lambda: datetime.now(UTC)

    def create(self, **fields) -> DraftOrder:
        draft = DraftOrder(
            id=uuid4(),
            estado="borrador",
            creado_en=self.clock(),
            resuelto_en=None,
            resuelto_por=None,
            **fields,
        )
        self.items[draft.id] = draft
        return draft

    def find_open(self, equipo_codigo: str, codigo_alarma: str, hours: float):
        since = self.clock() - timedelta(hours=hours)
        matches = [
            d
            for d in self.items.values()
            if d.estado == "borrador"
            and d.equipo_codigo == equipo_codigo
            and d.codigo_alarma == codigo_alarma
            and d.creado_en > since
        ]
        return max(matches, key=lambda d: d.creado_en) if matches else None

    def create_unless_open(self, hours: float, **fields):
        existing = self.find_open(fields["equipo_codigo"], fields["codigo_alarma"], hours)
        if existing is not None:
            return existing, False
        return self.create(**fields), True

    def create_resolved(self, *, id, estado, resuelto_por, comentario, **fields) -> DraftOrder:
        draft_id = UUID(str(id))
        if draft_id not in self.items:  # como "on conflict do nothing"
            self.items[draft_id] = DraftOrder(
                id=draft_id,
                estado=estado,
                creado_en=datetime.now(UTC),
                resuelto_en=datetime.now(UTC),
                resuelto_por=resuelto_por,
                comentario=comentario,
                **fields,
            )
        return self.items[draft_id]

    def get(self, draft_id: UUID) -> DraftOrder | None:
        return self.items.get(draft_id)

    def list(self, estado=None, limit: int = 100) -> list[DraftOrder]:
        drafts = [d for d in self.items.values() if estado is None or d.estado == estado]
        return sorted(drafts, key=lambda d: d.creado_en, reverse=True)[:limit]

    def resolve(self, draft_id: UUID, estado: str, resuelto_por: str) -> DraftOrder | None:
        draft = self.items.get(draft_id)
        if draft is None or draft.estado != "borrador":
            return None
        draft = draft.model_copy(
            update={
                "estado": estado,
                "resuelto_en": datetime.now(UTC),
                "resuelto_por": resuelto_por,
            }
        )
        self.items[draft_id] = draft
        return draft


class FakeStore(AgentStore):
    """AgentStore en memoria que cuenta cuántas veces se cerró."""

    def __init__(self, fragments) -> None:
        super().__init__(
            conversations=FakeConversationRepository(),
            drafts=FakeDraftRepository(),
            fragments=fragments,
            close=self._close,
        )
        self.closed = 0

    def _close(self) -> None:
        self.closed += 1
