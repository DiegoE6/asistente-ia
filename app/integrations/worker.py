"""Hilo de integraciones: procesa eventos de alarma y manda las notificaciones salientes.

Igual que la bitácora de la fase 8, es un hilo "demonio" (no impide que el proceso termine).
La cola durable es Postgres (`eventos_alarma` en `recibido`, `entregas_webhook` vencidas): si
la app se reinicia, nada se pierde. `threading.Event` solo sirve para despertarlo en cuanto
llega un webhook; si nadie lo despierta, revisa cada INTEGRACIONES_SONDEO_S segundos (para los
reintentos programados del webhook saliente).

Cada evento corre en su propio contexto de petición (`start_request`) y con su propio span de
OpenTelemetry: así las llamadas a Claude quedan en la bitácora con endpoint `alarma` y un
trace id, igual que una pregunta del chat.
"""

import logging
import threading
from collections.abc import Callable
from datetime import UTC, datetime

from app.agent.drafts import DraftRepository
from app.config import Settings, get_settings
from app.db import connect
from app.integrations.deliveries import DeliveryRepository, process_due
from app.integrations.diagnosis import Diagnoser, agent_diagnoser
from app.integrations.events import EventRepository
from app.integrations.processor import ProcessorDeps, process_event
from app.observability.context import end_request, start_request
from app.observability.tracing import trace_id_of, tracer
from app.sources.repository import SourceRepository

logger = logging.getLogger(__name__)

WEBHOOK_PATH = "/v1/webhooks/alarmas"  # para que la bitácora lo registre como `alarma`


def utcnow() -> datetime:
    return datetime.now(UTC)


def default_diagnoser(settings: Settings) -> Diagnoser | None:
    """El agente v1 real, o None si no hay ANTHROPIC_API_KEY (el borrador se crea sin IA)."""
    if not settings.ia_configurada:
        return None
    from app.dependencies import open_agent_store
    from app.llm.client import get_llm_client
    from app.rag.embeddings import get_embedder_loader, get_reranker

    return agent_diagnoser(
        settings,
        get_llm_client(settings),
        open_agent_store,
        get_embedder_loader(settings),
        get_reranker(settings),
    )


def run_once(
    settings: Settings,
    diagnose: Diagnoser | None,
    now: Callable[[], datetime] = utcnow,
) -> tuple[int, int]:
    """Procesa todos los eventos pendientes y las entregas vencidas. Devuelve cuántos de cada
    uno. Una conexión en autocommit: cada cambio de estado queda guardado al momento."""
    events_done = 0
    with connect(settings.database_url, autocommit=True) as conn:
        deps = ProcessorDeps(
            settings=settings,
            events=EventRepository(conn),
            drafts=DraftRepository(conn),
            deliveries=DeliveryRepository(conn),
            sources=SourceRepository(conn),
            diagnose=diagnose,
        )
        while (event := deps.events.claim_next()) is not None:
            with tracer().start_as_current_span("alarma") as span:
                span.set_attribute("alarma.evento_id", event.evento_id)
                span.set_attribute("alarma.equipo", event.equipo_codigo)
                span.set_attribute("alarma.codigo", event.codigo_alarma)
                token = start_request(trace_id_of(span) or event.id.hex, WEBHOOK_PATH)
                try:
                    final = process_event(event, deps)
                finally:
                    end_request(token)
                span.set_attribute("alarma.estado", final.estado)
            logger.info(
                "Alarma %s %s en %s: %s (costo_usd=%.6f)",
                event.evento_id,
                event.codigo_alarma,
                event.equipo_codigo,
                final.estado,
                final.costo_usd,
            )
            events_done += 1
        deliveries_done = process_due(deps.deliveries, settings, now)
    return events_done, deliveries_done


class IntegrationWorker:
    def __init__(self) -> None:
        self._wake = threading.Event()
        self._stop = threading.Event()
        self._thread: threading.Thread | None = None

    def start(self, settings: Settings | None = None) -> None:
        if self._thread is not None and self._thread.is_alive():
            return
        self._stop.clear()
        self._thread = threading.Thread(
            target=self._run, args=(settings or get_settings(),), name="integraciones", daemon=True
        )
        self._thread.start()

    def wake(self) -> None:
        """Avisa que hay trabajo (un webhook nuevo o un reintento manual)."""
        self._wake.set()

    def stop(self, timeout_s: float = 5.0) -> None:
        self._stop.set()
        self._wake.set()
        if self._thread is not None:
            self._thread.join(timeout_s)
            self._thread = None

    def _run(self, settings: Settings) -> None:
        diagnose: Diagnoser | None = None
        diagnose_ready = False
        while not self._stop.is_set():
            self._wake.clear()
            try:
                if not diagnose_ready:  # se crea una vez (el cliente de Claude se reutiliza)
                    diagnose = default_diagnoser(settings)
                    diagnose_ready = True
                run_once(settings, diagnose)
            except Exception as exc:  # Postgres caído, etc.: se registra y se reintenta luego
                logger.error("El hilo de integraciones falló en esta vuelta: %s", exc)
            self._wake.wait(settings.integraciones_sondeo_s)


worker = IntegrationWorker()

__all__ = ["IntegrationWorker", "run_once", "worker"]
