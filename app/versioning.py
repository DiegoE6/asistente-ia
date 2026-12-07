"""Política de versiones de la API (fase 10). También va en la descripción de OpenAPI (/docs).

- `/v1` es estable: solo cambios compatibles (campos nuevos opcionales, endpoints nuevos).
  Quitar o renombrar un campo, o cambiar su significado, pide una versión nueva.
- `/v2` es experimental (el grafo multi-agente): puede cambiar sin aviso.
- Para retirar una versión: se anuncia con los headers `Deprecation` (desde cuándo, RFC 9745),
  `Sunset` (cuándo deja de responder, RFC 8594) y `Link: <...>; rel="successor-version"`.
  Se mantiene al menos 90 días entre el aviso y el retiro.
"""

from datetime import UTC, datetime
from email.utils import format_datetime

from fastapi import Response

POLICY = """
**Versiones.** `/v1` es estable: solo recibe cambios compatibles. `/v2` es experimental.
Una versión que se va a retirar responde con los headers `Deprecation` (desde cuándo),
`Sunset` (cuándo deja de responder) y `Link: <...>; rel="successor-version"`, con al menos 90
días de aviso.

**Autenticación.** Header `X-API-Key` (obligatorio si `REQUIERE_API_KEY=true`). Permisos:
`lectura` (GET), `agente` (preguntar), `webhooks` (recibir alarmas) y `admin` (subir, borrar,
confirmar o descartar órdenes, reintentar entregas). Los endpoints caros tienen rate limit
(429 con `Retry-After`).

**Webhook de alarmas.** `POST /v1/webhooks/alarmas` con firma HMAC-SHA256 en `X-Firma`
(`t=<unix>,v1=<hex>`) sobre `"<t>." + cuerpo`; ventana de 5 minutos e idempotencia por
`evento_id`.
"""


def mark_deprecated(
    response: Response, *, since: datetime, sunset: datetime, successor: str
) -> None:
    """Agrega los headers de obsolescencia a una respuesta (aún no se usa: ninguna versión
    está obsoleta). `Deprecation` va como fecha estructurada `@<unix>`."""
    response.headers["Deprecation"] = f"@{int(since.astimezone(UTC).timestamp())}"
    response.headers["Sunset"] = format_datetime(sunset.astimezone(UTC), usegmt=True)
    response.headers["Link"] = f'<{successor}>; rel="successor-version"'
