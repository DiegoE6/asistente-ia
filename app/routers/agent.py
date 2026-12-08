"""Endpoint del agente con herramientas (SSE) y lectura de conversaciones."""

from collections.abc import Iterator
from datetime import datetime
from typing import Annotated
from uuid import UUID

from fastapi import APIRouter, Depends, HTTPException, Query, status
from fastapi.sse import EventSourceResponse, ServerSentEvent
from pydantic import BaseModel, Field

from app.agent.conversations import (
    ConversationSummary,
    Turn,
    build_turns,
    same_family,
    summary_from_row,
)
from app.agent.loop import AgentStore, AgentTurn, run_turn
from app.agent.memory import StoredMessage
from app.dependencies import (
    AgentStoreFactoryDep,
    ConversationRepoDep,
    SettingsDep,
    SourceRepoDep,
)
from app.examples import EXAMPLE_PLANT
from app.llm.client import LLMClientDep, resolve_model
from app.llm.prompts import AGENT_PROMPT
from app.rag.embeddings import EmbedderLoaderDep, RerankerDep
from app.sources.repository import Source

router = APIRouter(prefix="/v1", tags=["agente"])


class AgentRequest(BaseModel):
    mensaje: str = Field(
        min_length=1, examples=["¿Cuántas correctivas tuvo EX-03 en 2026 y qué dice el manual?"]
    )
    conversacion_id: UUID | None = Field(
        default=None, description="Para seguir una conversación; si no se manda, empieza una"
    )
    fuente_id: UUID | None = Field(
        default=None, description="Base de historial; si no se manda, la planta de ejemplo"
    )


def _resolve_source(
    request: AgentRequest,
    store: AgentStore,
    sources: SourceRepoDep,
    expected_version: str = AGENT_PROMPT,
) -> tuple[Source, UUID | None]:
    """La base activa y, si se sigue una conversación, su id. Una conversación queda atada a
    la base con la que empezó."""
    if request.conversacion_id is not None:
        conversation = store.conversations.get(request.conversacion_id)
        if conversation is None:
            raise HTTPException(status.HTTP_404_NOT_FOUND, "No existe esa conversación.")
        if not same_family(conversation.prompt_version, expected_version):
            raise HTTPException(
                status.HTTP_422_UNPROCESSABLE_CONTENT,
                "Esa conversación es de la otra versión del agente (/v1 o /v2); empieza una nueva.",
            )
        if request.fuente_id is not None and request.fuente_id != conversation.fuente_id:
            raise HTTPException(
                status.HTTP_422_UNPROCESSABLE_CONTENT,
                "Esta conversación usa otra base; empieza una conversación nueva para cambiarla.",
            )
        source = sources.get(conversation.fuente_id) if conversation.fuente_id else None
        if source is None:
            raise HTTPException(
                status.HTTP_409_CONFLICT,
                "La base de esta conversación se borró; empieza una conversación nueva.",
            )
        return source, conversation.id
    if request.fuente_id is not None:
        source = sources.get(request.fuente_id)
        if source is None:
            raise HTTPException(status.HTTP_404_NOT_FOUND, "No existe esa fuente de datos.")
        return source, None
    source = sources.get_by_path(EXAMPLE_PLANT)
    if source is None:
        raise HTTPException(
            status.HTTP_409_CONFLICT,
            "La planta de ejemplo no está registrada; reinicia la app o manda fuente_id.",
        )
    return source, None


def _prepare_turn(
    request: AgentRequest,
    settings: SettingsDep,
    sources: SourceRepoDep,
    open_store: AgentStoreFactoryDep,
    _client: LLMClientDep,  # sin clave de Anthropic responde 503 antes de abrir la conexión
) -> AgentTurn:
    """Valida todo ANTES de empezar el stream, para que los errores sean HTTP reales."""
    message = request.mensaje.strip()
    if not message or len(message) > settings.agente_max_caracteres:
        raise HTTPException(
            status.HTTP_422_UNPROCESSABLE_CONTENT,
            f"El mensaje debe tener entre 1 y {settings.agente_max_caracteres} caracteres.",
        )
    model = resolve_model(settings, None)
    store = open_store()
    try:
        source, conversation_id = _resolve_source(request, store, sources)
        path = settings.data_dir / source.ruta_archivo
        if not path.exists():
            raise HTTPException(status.HTTP_409_CONFLICT, "El archivo de esta base ya no existe.")
        if conversation_id is None:
            conversation = store.conversations.create(source.id, AGENT_PROMPT)
        else:
            conversation = store.conversations.get(conversation_id)
    except BaseException:
        store.close()
        raise
    return AgentTurn(
        store=store,
        conversation=conversation,
        source=source,
        source_path=path,
        message=message,
        model=model,
    )


@router.post("/agente", response_class=EventSourceResponse)
def agent(
    turn: Annotated[AgentTurn, Depends(_prepare_turn)],
    settings: SettingsDep,
    client: LLMClientDep,
    load_embedder: EmbedderLoaderDep,
    load_reranker: RerankerDep,
) -> Iterator[ServerSentEvent]:
    """Agente de mantenimiento con herramientas (manuales, historial, órdenes en borrador).

    Eventos SSE, en el orden en que pasan:

    - `herramienta`: Claude pidió una herramienta, `{"id", "nombre", "entrada"}`;
    - `resultado`: resumen de lo que devolvió, `{"id", "nombre", "resumen", "error"}`;
    - `sql`: la consulta que se ejecutó (o su error), `{"consulta", "proposito", "filas"}`;
    - `borrador`: la orden en borrador que se creó, con `advertencias`;
    - `riesgo`: la estimación de riesgo usada (modelo, versión, fecha de corte, equipos);
    - `texto`: un fragmento de la respuesta (con marcas de cita `[1]`);
    - `citas`: al final, manual, página y texto citado de cada `[n]`;
    - `uso`: al final, tokens, costo, iteraciones, `conversacion_id` y `stop_reason`;
    - `error`: si algo falla a la mitad.

    Para seguir la conversación, manda el `conversacion_id` del evento `uso`.
    """
    yield from run_turn(client, settings, turn, load_embedder, load_reranker)


class ConversationView(BaseModel):
    id: UUID
    fuente_id: UUID | None
    prompt_version: str
    creado_en: datetime
    mensajes: list[StoredMessage]


@router.get("/conversaciones/{conversation_id}", response_model=ConversationView)
def get_conversation(conversation_id: UUID, repo: ConversationRepoDep) -> ConversationView:
    """La conversación completa, tal como se guardó (incluye herramientas y resultados)."""
    conversation = repo.get(conversation_id)
    if conversation is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "No existe esa conversación.")
    return ConversationView(**conversation.model_dump(), mensajes=repo.messages(conversation_id))


@router.get("/conversaciones", response_model=list[ConversationSummary])
def list_conversations(
    repo: ConversationRepoDep,
    limite: Annotated[int, Query(ge=1, le=100)] = 30,
    desde: Annotated[int, Query(ge=0, description="Cuántas saltar (paginación)")] = 0,
) -> list[ConversationSummary]:
    """Conversaciones de /v1 y /v2, de la más reciente a la más vieja (por su último mensaje),
    con su versión, su base y la primera pregunta. Para la barra lateral de la interfaz."""
    return [summary_from_row(row) for row in repo.summaries(limite, desde)]


@router.get("/conversaciones/{conversation_id}/turnos", response_model=list[Turn])
def get_turns(conversation_id: UUID, repo: ConversationRepoDep) -> list[Turn]:
    """Los turnos de una conversación en texto (pregunta, respuesta y costo), para reabrirla.

    No incluye el recorrido de herramientas ni las citas de esos turnos.
    """
    if repo.get(conversation_id) is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "No existe esa conversación.")
    return build_turns(repo.messages(conversation_id))
