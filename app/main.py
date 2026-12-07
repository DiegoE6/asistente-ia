import logging
from collections.abc import AsyncIterator, Awaitable, Callable
from contextlib import asynccontextmanager, nullcontext
from uuid import uuid4

import psycopg
from fastapi import Depends, FastAPI, Request, Response
from opentelemetry import trace
from opentelemetry.instrumentation.fastapi import FastAPIInstrumentor

from app.config import get_settings
from app.db import connect
from app.examples import load_examples
from app.graph.checkpoint import setup_checkpointer
from app.integrations.access import check_access
from app.integrations.events import EventRepository
from app.integrations.worker import worker as integrations
from app.manuals.repository import ManualRepository
from app.mcp.http import mount_mcp
from app.migrations import apply_migrations
from app.observability.bitacora import writer as bitacora
from app.observability.context import end_request, start_request
from app.observability.tracing import setup_tracing, shutdown_tracing, trace_id_of
from app.rag.embeddings import load_embedder
from app.rag.indexing import index_pending
from app.rag.repository import FragmentRepository
from app.routers import (
    agent,
    agent_v2,
    chat,
    drafts,
    events,
    health,
    manuals,
    observability,
    reports,
    sources,
    webhooks,
)
from app.sources.repository import SourceRepository
from app.versioning import POLICY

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
    postgres_ok = False
    try:
        with connect() as conn:
            apply_migrations(conn)
            # Fase 10: eventos que quedaron a medias por un apagado pasan a `error`.
            interrupted = EventRepository(conn).mark_interrupted()
            if interrupted:
                logger.warning("%d evento(s) de alarma quedaron interrumpidos", interrupted)
        postgres_ok = True
        with connect() as conn:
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
    # Fase 10: hilo que procesa alarmas y manda notificaciones (necesita Postgres).
    if postgres_ok:
        integrations.start(settings)
    if settings.webhook_salida_url and settings.webhook_secreto_salida is None:
        logger.warning("WEBHOOK_SALIDA_URL sin WEBHOOK_SECRETO_SALIDA: no se mandan notificaciones")
    # Fase 9: si /mcp está montado, su administrador de sesiones corre mientras la API esté arriba.
    async with mcp_http() if mcp_http else nullcontext():
        yield
    # Al apagar: se detiene el hilo de integraciones, se escriben las filas pendientes de la
    # bitácora y se mandan las trazas.
    integrations.stop()
    bitacora.flush()
    shutdown_tracing()


app = FastAPI(
    title="asistente-ia",
    description=(
        "Copiloto de mantenimiento industrial: manuales de equipos e historial de planta.\n"
        + POLICY
    ),
    version="0.10.0",
    lifespan=lifespan,
    # Fase 10: API key con permisos y rate limit antes de cada endpoint (ver access.py).
    dependencies=[Depends(check_access)],
)

setup_tracing(get_settings())
# Un span por petición HTTP (la raíz de cada traza). Va por fuera de todos los middlewares.
# Sin los spans internos de ASGI ("http send/receive"): por cada evento SSE habría uno.
FastAPIInstrumentor.instrument_app(app, excluded_urls="health", exclude_spans=["receive", "send"])


@app.middleware("http")
async def trace_id(request: Request, call_next: Callable[[Request], Awaitable[Response]]):
    """Cada petición lleva un trace id (el de OpenTelemetry): va en el header X-Trace-Id, en
    el evento `uso` y en cada fila de la bitácora, para ligar la respuesta con su traza."""
    trace_id = trace_id_of(trace.get_current_span()) or uuid4().hex
    token = start_request(trace_id, request.url.path)
    try:
        response = await call_next(request)
    finally:
        end_request(token)
    response.headers["X-Trace-Id"] = trace_id
    return response


app.include_router(health.router)
app.include_router(sources.router)
app.include_router(manuals.router)
app.include_router(chat.router)
app.include_router(reports.router)
app.include_router(agent.router)
app.include_router(drafts.router)
app.include_router(agent_v2.router)
app.include_router(observability.router)
app.include_router(webhooks.router)
app.include_router(events.router)
# Fase 9: servidor MCP por HTTP en /mcp, solo si MCP_TOKEN tiene valor (ver app/mcp/http.py).
mcp_http = mount_mcp(app, get_settings())
