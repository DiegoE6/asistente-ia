"""Agente multi-agente con LangGraph (fase 5): /v2/agente, reanudar y el diagrama del grafo.

`/v1/agente` (fase 4) sigue igual; los dos se comparan en las evals de la fase 6.
"""

from collections.abc import Iterator
from datetime import datetime
from typing import Annotated, Any
from uuid import UUID

from fastapi import APIRouter, Depends, HTTPException, Query, status
from fastapi.sse import EventSourceResponse, ServerSentEvent
from langgraph.types import Command
from pydantic import BaseModel, Field

from app.agent.conversations import question_text
from app.agent.tool_loop import Budget
from app.dependencies import GraphResourcesFactoryDep, SettingsDep, SourceRepoDep
from app.graph.build import mermaid
from app.graph.deps import GraphDeps
from app.graph.stream import (
    GraphResources,
    GraphRun,
    compile_graph,
    pending_interrupt,
    run_graph,
    spent_so_far,
    thread_config,
)
from app.llm.client import LLMClientDep, resolve_model
from app.llm.prompts import GRAPH_VERSION
from app.observability.context import annotate
from app.rag.embeddings import EmbedderLoaderDep, RerankerDep
from app.routers.agent import AgentRequest, _resolve_source
from app.sources.repository import Source

router = APIRouter(prefix="/v2/agente", tags=["agente v2 (multi-agente)"])


class ResumeRequest(BaseModel):
    aprobado: bool
    resuelto_por: str = Field(min_length=1, max_length=100, examples=["Ana"])
    comentario: str | None = Field(default=None, max_length=1000)


def _conflict(message: str) -> HTTPException:
    return HTTPException(status.HTTP_409_CONFLICT, message)


def _lock_and_snapshot(resources: GraphResources, conversation_id: UUID):
    if not resources.try_lock(conversation_id):
        raise _conflict("Esta conversación ya tiene una respuesta en curso; espera a que termine.")
    graph = compile_graph(resources.checkpointer)
    return graph.get_state(thread_config(conversation_id))


def _deps(
    settings,
    client,
    resources: GraphResources,
    source: Source,
    conversation_id: UUID,
    load_embedder,
    load_reranker,
    spent: float = 0.0,
) -> GraphDeps:
    path = settings.data_dir / source.ruta_archivo
    if not path.exists():
        raise _conflict("El archivo de esta base ya no existe.")
    return GraphDeps(
        client=client,
        settings=settings,
        model=resolve_model(settings, None),
        store=resources.store,
        source=source,
        source_path=path,
        conversation_id=conversation_id,
        load_embedder=load_embedder,
        load_reranker=load_reranker,
        budget=Budget(settings.grafo_presupuesto_usd, spent),
    )


def _prepare_ask(
    request: AgentRequest,
    settings: SettingsDep,
    sources: SourceRepoDep,
    open_resources: GraphResourcesFactoryDep,
    client: LLMClientDep,
    load_embedder: EmbedderLoaderDep,
    load_reranker: RerankerDep,
) -> GraphRun:
    """Valida todo antes de empezar el stream, para que los errores sean HTTP reales."""
    message = request.mensaje.strip()
    if not message or len(message) > settings.agente_max_caracteres:
        raise HTTPException(
            status.HTTP_422_UNPROCESSABLE_CONTENT,
            f"El mensaje debe tener entre 1 y {settings.agente_max_caracteres} caracteres.",
        )
    resources = open_resources()
    try:
        source, conversation_id = _resolve_source(
            request, resources.store, sources, expected_version=GRAPH_VERSION
        )
        if conversation_id is None:
            conversation_id = resources.store.conversations.create(source.id, GRAPH_VERSION).id
        annotate(conversacion_id=conversation_id, pregunta=message)
        snapshot = _lock_and_snapshot(resources, conversation_id)
        if pending_interrupt(snapshot) is not None:
            raise _conflict(
                "Hay una orden esperando aprobación en esta conversación: apruébala o "
                "recházala con /reanudar antes de preguntar otra cosa."
            )
        deps = _deps(
            settings, client, resources, source, conversation_id, load_embedder, load_reranker
        )
    except BaseException:
        resources.close()
        raise
    return GraphRun(resources, deps, {"mensaje": message}, user_text=message)


def _prepare_resume(
    conversation_id: UUID,
    body: ResumeRequest,
    settings: SettingsDep,
    sources: SourceRepoDep,
    open_resources: GraphResourcesFactoryDep,
    client: LLMClientDep,
    load_embedder: EmbedderLoaderDep,
    load_reranker: RerankerDep,
) -> GraphRun:
    resources = open_resources()
    try:
        conversation = resources.store.conversations.get(conversation_id)
        if conversation is None:
            raise HTTPException(status.HTTP_404_NOT_FOUND, "No existe esa conversación.")
        if conversation.prompt_version != GRAPH_VERSION:
            raise HTTPException(
                status.HTTP_422_UNPROCESSABLE_CONTENT, "Esa conversación no es de /v2/agente."
            )
        source = sources.get(conversation.fuente_id) if conversation.fuente_id else None
        if source is None:
            raise _conflict("La base de esta conversación se borró.")
        annotate(conversacion_id=conversation_id)
        snapshot = _lock_and_snapshot(resources, conversation_id)
        if pending_interrupt(snapshot) is None:
            raise _conflict("Esta conversación no tiene ninguna orden esperando aprobación.")
        deps = _deps(
            settings,
            client,
            resources,
            source,
            conversation_id,
            load_embedder,
            load_reranker,
            spent=spent_so_far(snapshot),  # el presupuesto sigue contando la misma pregunta
        )
    except BaseException:
        resources.close()
        raise
    return GraphRun(resources, deps, Command(resume=body.model_dump()), user_text=None)


@router.post("", response_class=EventSourceResponse)
def ask(run: Annotated[GraphRun, Depends(_prepare_ask)]) -> Iterator[ServerSentEvent]:
    """Pregunta al grafo multi-agente. Mismos eventos que `/v1/agente`, más:

    - `nodo`: qué nodo empieza, termina o se pausa (`{"nodo", "fase", "ms"}`);
    - `aprobacion_requerida`: la orden propuesta; el grafo queda pausado hasta `/reanudar`;
    - `revision`: la revisión de salida (fuente y números verificados).

    Los eventos de herramientas llevan `agente` (manual, historial u ordenes).
    """
    yield from run_graph(run)


@router.post("/{conversation_id}/reanudar", response_class=EventSourceResponse)
def resume(run: Annotated[GraphRun, Depends(_prepare_resume)]) -> Iterator[ServerSentEvent]:
    """Aprueba o rechaza la orden pendiente y el grafo sigue desde donde se pausó.

    Aprobada: se guarda en `ordenes_borrador` como `confirmada`; rechazada, como `descartada`.
    409 si la conversación no tiene una orden esperando aprobación.
    """
    yield from run_graph(run)


class PendingApproval(BaseModel):
    conversacion_id: UUID
    fuente_id: UUID | None
    fuente_nombre: str | None
    pregunta: str
    creado_en: datetime
    propuesta: dict[str, Any]


PENDING_MAX = 50


@router.get("/pendientes", response_model=list[PendingApproval])
def pending_approvals(
    open_resources: GraphResourcesFactoryDep,
    conversacion_id: UUID | None = None,
    limite: Annotated[int, Query(ge=1, le=PENDING_MAX)] = PENDING_MAX,
) -> list[PendingApproval]:
    """Órdenes propuestas por /v2 que esperan aprobación (el grafo está pausado).

    Solo lectura. Primero un SQL elige las conversaciones cuyo último mensaje es del usuario
    (el turno no terminó); luego el checkpointer confirma cuáles están pausadas y trae la
    propuesta. No toma el candado de la conversación.
    """
    resources = open_resources()
    try:
        candidates = resources.store.conversations.awaiting_answer(
            GRAPH_VERSION, limite, conversacion_id
        )
        graph = compile_graph(resources.checkpointer)
        pending = []
        for row in candidates:
            interrupt = pending_interrupt(graph.get_state(thread_config(row["id"])))
            if interrupt is None:
                continue  # el turno falló o se cortó: no hay orden esperando
            pending.append(
                PendingApproval(
                    conversacion_id=row["id"],
                    fuente_id=row["fuente_id"],
                    fuente_nombre=row["fuente_nombre"],
                    pregunta=question_text(row["ultimo_mensaje"]),
                    creado_en=row["creado_en"],
                    propuesta=interrupt["propuesta"],
                )
            )
        return pending
    finally:
        resources.close()


@router.get("/grafo")
def graph_diagram() -> dict[str, str]:
    """El grafo en Mermaid, generado por LangGraph (pégalo en mermaid.live para verlo)."""
    return {"mermaid": mermaid()}
