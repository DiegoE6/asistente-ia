import logging
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager

import psycopg
from fastapi import FastAPI

from app.config import get_settings
from app.db import connect
from app.examples import load_examples
from app.manuals.repository import ManualRepository
from app.migrations import apply_migrations
from app.routers import chat, health, manuals, reports, sources
from app.sources.repository import SourceRepository

logger = logging.getLogger(__name__)


@asynccontextmanager
async def lifespan(app: FastAPI) -> AsyncIterator[None]:
    """Lo que va antes del `yield` corre una vez al arrancar la app; lo de después, al apagarla.

    Al arrancar: aplica las migraciones pendientes y registra los datos de ejemplo.
    Si Postgres no responde, la app arranca igual y `/health` lo reporta como "degradado".
    """
    try:
        with connect() as conn:
            apply_migrations(conn)
            load_examples(get_settings(), SourceRepository(conn), ManualRepository(conn))
    except psycopg.OperationalError as exc:
        logger.error("No se pudo preparar Postgres al arrancar: %s", exc)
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
