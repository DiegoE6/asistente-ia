"""Dependencias de FastAPI compartidas por los routers.

Los routers piden el repositorio con `Depends(get_source_repository)`; en las pruebas se
reemplaza con `app.dependency_overrides` por uno en memoria, sin Postgres.
"""

from collections.abc import Callable
from typing import Annotated

import psycopg
from fastapi import Depends
from langgraph.checkpoint.postgres import PostgresSaver

from app.agent.drafts import DraftRepository
from app.agent.loop import AgentStore
from app.agent.memory import ConversationRepository
from app.config import Settings, get_settings
from app.db import connect, get_db
from app.graph.checkpoint import connect_checkpointer
from app.graph.stream import GraphResources
from app.integrations.deliveries import DeliveryRepository
from app.integrations.events import EventRepository
from app.manuals.repository import ManualRepository
from app.rag.repository import FragmentRepository
from app.sources.repository import SourceRepository

SettingsDep = Annotated[Settings, Depends(get_settings)]


def get_source_repository(conn: Annotated[psycopg.Connection, Depends(get_db)]) -> SourceRepository:
    return SourceRepository(conn)


def get_manual_repository(conn: Annotated[psycopg.Connection, Depends(get_db)]) -> ManualRepository:
    return ManualRepository(conn)


def get_fragment_repository(
    conn: Annotated[psycopg.Connection, Depends(get_db)],
) -> FragmentRepository:
    return FragmentRepository(conn)


SourceRepoDep = Annotated[SourceRepository, Depends(get_source_repository)]
ManualRepoDep = Annotated[ManualRepository, Depends(get_manual_repository)]
FragmentRepoDep = Annotated[FragmentRepository, Depends(get_fragment_repository)]


def get_draft_repository(conn: Annotated[psycopg.Connection, Depends(get_db)]) -> DraftRepository:
    return DraftRepository(conn)


def get_conversation_repository(
    conn: Annotated[psycopg.Connection, Depends(get_db)],
) -> ConversationRepository:
    return ConversationRepository(conn)


def open_agent_store(url: str | None = None) -> AgentStore:
    """Conexión propia del agente, en autocommit. No es la de `get_db`: el stream SSE sigue
    corriendo después de que el endpoint regresa, y esa conexión podría cerrarse antes. La
    cierra `run_turn` al terminar."""
    conn = connect(url, autocommit=True)
    return AgentStore(
        conversations=ConversationRepository(conn),
        drafts=DraftRepository(conn),
        fragments=FragmentRepository(conn),
        close=conn.close,
    )


def get_agent_store_factory() -> Callable[[], AgentStore]:
    """Se reemplaza en las pruebas por una que devuelve repositorios en memoria."""
    return open_agent_store


DraftRepoDep = Annotated[DraftRepository, Depends(get_draft_repository)]
ConversationRepoDep = Annotated[ConversationRepository, Depends(get_conversation_repository)]
AgentStoreFactoryDep = Annotated[Callable[[], AgentStore], Depends(get_agent_store_factory)]


def open_graph_resources(url: str | None = None) -> GraphResources:
    """Para /v2: repositorios en una conexión (autocommit) y el checkpointer en otra. El
    candado es un advisory lock de Postgres por conversación: se libera al cerrar la conexión,
    así dos peticiones no corren (ni reanudan) la misma conversación al mismo tiempo."""
    store = open_agent_store(url)
    checkpoint_conn = connect_checkpointer(url or get_settings().database_url)
    store_conn = store.conversations.conn

    def try_lock(conversation_id) -> bool:
        row = store_conn.execute(
            "select pg_try_advisory_lock(hashtextextended(%s, 0)) as ok", (str(conversation_id),)
        ).fetchone()
        return bool(row["ok"])

    def close() -> None:
        store.close()
        checkpoint_conn.close()

    return GraphResources(
        store=store,
        checkpointer=PostgresSaver(checkpoint_conn),
        try_lock=try_lock,
        close=close,
    )


def get_graph_resources_factory() -> Callable[[], GraphResources]:
    """Se reemplaza en las pruebas por repositorios en memoria y un checkpointer en memoria."""
    return open_graph_resources


GraphResourcesFactoryDep = Annotated[
    Callable[[], GraphResources], Depends(get_graph_resources_factory)
]


# --------------------------------------------------------------- integraciones (fase 10)


def get_event_repository(conn: Annotated[psycopg.Connection, Depends(get_db)]) -> EventRepository:
    return EventRepository(conn)


def get_delivery_repository(
    conn: Annotated[psycopg.Connection, Depends(get_db)],
) -> DeliveryRepository:
    return DeliveryRepository(conn)


EventRepoDep = Annotated[EventRepository, Depends(get_event_repository)]
DeliveryRepoDep = Annotated[DeliveryRepository, Depends(get_delivery_repository)]
