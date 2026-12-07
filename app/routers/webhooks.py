"""Webhook entrante de alarmas: el sistema de la planta (SCADA/PLC) avisa que saltó una alarma.

Orden de las revisiones (la más barata primero, y nada se parsea antes de la firma):

1. API key y rate limit (dependencia global, `app/integrations/access.py`).
2. Tamaño del cuerpo (413).
3. Firma HMAC y ventana de 5 minutos (401). Sin secreto configurado: 503.
4. Payload estricto con Pydantic y fecha razonable (422).
5. Equipo y alarma existen en la planta, en solo lectura (422).
6. Idempotencia: el mismo `evento_id` responde 200 con el estado del primero; con otro cuerpo, 409.

Si todo pasa, se guarda en `recibido`, se despierta al hilo de integraciones y se responde
202 de inmediato: el diagnóstico (que tarda segundos) corre en segundo plano.
"""

import logging
from datetime import UTC, datetime

from fastapi import APIRouter, Header, HTTPException, Request, status
from fastapi.concurrency import run_in_threadpool
from fastapi.responses import JSONResponse
from pydantic import ValidationError

from app.dependencies import EventRepoDep, SettingsDep, SourceRepoDep
from app.integrations import signing
from app.integrations.events import (
    AlarmEvent,
    body_hash,
    check_time_window,
    event_status,
)
from app.integrations.plant import PlantError, lookup_alarm, resolve_source
from app.integrations.worker import worker
from app.observability.context import current_trace_id

logger = logging.getLogger(__name__)

router = APIRouter(prefix="/v1/webhooks", tags=["webhooks"])

INVALID_SIGNATURE = "Firma inválida o vencida."


def _handle(
    body: bytes,
    firma: str | None,
    settings: SettingsDep,
    sources: SourceRepoDep,
    events: EventRepoDep,
) -> JSONResponse:
    if settings.webhook_secreto_entrante is None:
        raise HTTPException(
            status.HTTP_503_SERVICE_UNAVAILABLE,
            "El webhook de alarmas no está configurado (falta WEBHOOK_SECRETO_ENTRANTE).",
        )
    try:
        signing.verify(
            settings.webhook_secreto_entrante.get_secret_value(),
            firma,
            body,
            tolerance_s=settings.webhook_tolerancia_s,
        )
    except signing.SignatureError as exc:
        logger.warning("Webhook de alarma rechazado: %s", exc)
        raise HTTPException(status.HTTP_401_UNAUTHORIZED, INVALID_SIGNATURE) from exc

    try:
        event = AlarmEvent.model_validate_json(body)
    except ValidationError as exc:
        # Sin `input`: no se devuelve lo que mandó el emisor, solo qué campo falló y por qué.
        raise HTTPException(
            status.HTTP_422_UNPROCESSABLE_CONTENT,
            exc.errors(include_url=False, include_input=False, include_context=False),
        ) from exc
    if (problem := check_time_window(event, datetime.now(UTC))) is not None:
        raise HTTPException(status.HTTP_422_UNPROCESSABLE_CONTENT, problem)

    try:
        source, path = resolve_source(settings, sources)
    except PlantError as exc:
        raise HTTPException(status.HTTP_503_SERVICE_UNAVAILABLE, str(exc)) from exc
    try:
        lookup_alarm(path, event.equipo_codigo, event.codigo_alarma)
    except PlantError as exc:
        raise HTTPException(status.HTTP_422_UNPROCESSABLE_CONTENT, str(exc)) from exc

    digest = body_hash(body)
    stored, created = events.insert_if_new(event, digest, source.id, current_trace_id())
    if not created:
        if stored.cuerpo_sha256 != digest:
            raise HTTPException(
                status.HTTP_409_CONFLICT,
                "Ese evento_id ya llegó con otro contenido; usa un evento_id nuevo.",
            )
        return JSONResponse(event_status(stored), status_code=status.HTTP_200_OK)
    worker.wake()
    return JSONResponse(event_status(stored), status_code=status.HTTP_202_ACCEPTED)


@router.post(
    "/alarmas",
    status_code=status.HTTP_202_ACCEPTED,
    responses={
        200: {"description": "Evento repetido: el estado del primero"},
        401: {"description": "Firma ausente, inválida o fuera de la ventana de 5 minutos"},
        409: {"description": "Mismo evento_id con otro contenido"},
        413: {"description": "Cuerpo demasiado grande"},
        422: {"description": "Payload inválido o equipo/alarma desconocidos"},
        429: {"description": "Rate limit (header Retry-After)"},
        503: {"description": "Webhook sin configurar"},
    },
)
async def receive_alarm(
    request: Request,
    settings: SettingsDep,
    sources: SourceRepoDep,
    events: EventRepoDep,
    x_firma: str | None = Header(default=None, description="t=<unix>,v1=<hmac hex>"),
) -> JSONResponse:
    """Recibe una alarma firmada y la encola para diagnóstico. Responde 202 de inmediato.

    Cuerpo: `evento_id`, `equipo_codigo`, `codigo_alarma`, `ocurrio_en` (con zona horaria),
    `severidad` (baja, media, alta) y `lecturas` opcionales (`vibracion_mm_s`,
    `temperatura_c`, `presion_bar`, `corriente_a`). Ningún otro campo se acepta.
    """
    declared = request.headers.get("content-length")
    if declared and declared.isdigit() and int(declared) > settings.webhook_max_bytes:
        raise HTTPException(status.HTTP_413_CONTENT_TOO_LARGE, "El cuerpo es demasiado grande.")
    body = await request.body()  # los bytes crudos: la firma se calcula sobre ellos
    if len(body) > settings.webhook_max_bytes:
        raise HTTPException(status.HTTP_413_CONTENT_TOO_LARGE, "El cuerpo es demasiado grande.")
    # El resto usa Postgres y SQLite (bloqueante): va al pool de hilos para no frenar el loop.
    return await run_in_threadpool(_handle, body, x_firma, settings, sources, events)
