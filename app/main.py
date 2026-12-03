import logging
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager

import psycopg
from fastapi import FastAPI

from app.config import get_settings
from app.db import connect
from app.examples import load_examples
from app.graph.checkpoint import setup_checkpointer
from app.manuals.repository import ManualRepository
from app.migrations import apply_migrations
from app.rag.embeddings import load_embedder
from app.rag.indexing import index_pending
from app.rag.repository import FragmentRepository
from app.routers import agent, agent_v2, chat, drafts, health, manuals, reports, sources
from app.sources.repository import SourceRepository

logger = logging.getLogger(__name__)


def configure_logging() -> None:
    """Muestra en consola los logs INFO de la app (`app.*`): migraciones, avance del indexado,
    costo de cada llamada a Claude. Sin esto Python solo muestra WARNING en adelante."""
    app_logger = logging.getLogger("app")
    if not app_logger.handlers:
        handler = logging.StreamHandler()
        handler.setFormatter(logging.Formatter("%(levelname)-9s %(name)s: %(message)s"))
        app_logger.addHandler(handler)
    app_logger.setLevel(logging.INFO)


@asynccontextmanager
async def lifespan(app: FastAPI) -> AsyncIterator[None]:
    """Lo que va antes del `yield` corre una vez al arrancar la app; lo de después, al apagarla.

    Al arrancar: aplica las migraciones pendientes, registra los datos de ejemplo e indexa
    los manuales que falten (síncrono: la primera vez descarga el modelo de embeddings).
    Si Postgres no responde, la app arranca igual y `/health` lo reporta como "degradado".
    """
    configure_logging()
    settings = get_settings()
    try:
        with connect() as conn:
            apply_migrations(conn)
            manuals_repo = ManualRepository(conn)
            load_examples(settings, SourceRepository(conn), manuals_repo)
        setup_checkpointer(settings.database_url)  # tablas del checkpointer de LangGraph
        with connect() as conn:  # otra conexión: el indexado no deshace lo anterior si falla
            index_pending(
                settings,
                ManualRepository(conn),
                FragmentRepository(conn),
                lambda: load_embedder(settings.embeddings_modelo, settings.embeddings_cache_dir),
            )
    except psycopg.OperationalError as exc:
        logger.error("No se pudo preparar Postgres al arrancar: %s", exc)
    except Exception as exc:  # p. ej. sin internet para descargar el modelo la primera vez
        logger.error("No se pudo indexar los manuales al arrancar: %s", exc)
    yield


app = FastAPI(
    title="asistente-ia",
    description="Copiloto de mantenimiento industrial: manuales de equipos e historial de planta.",
    version="0.1.0",
    lifespan=lifespan,
)

app.include_router(health.router)
app.include_router(sources.router)
app.include_router(manuals.router)
app.include_router(chat.router)
app.include_router(reports.router)
app.include_router(agent.router)
app.include_router(drafts.router)
app.include_router(agent_v2.router)
