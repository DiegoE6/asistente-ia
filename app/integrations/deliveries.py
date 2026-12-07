"""Webhook saliente: avisa a otro sistema (Slack, Teams, un CMMS) cuando se crea un borrador
automático.

Cada notificación es una fila de `entregas_webhook`. El hilo de integraciones manda las que
ya "vencieron" (`proximo_intento_en <= ahora`). Si falla, la vuelve a programar con backoff
exponencial: 1, 2, 4 y 8 minutos. Al agotar `max_intentos` (5) queda `fallida`: es la
"dead letter", que una persona puede reintentar desde la página Eventos. Cada intento deja un
registro en `entregas_intentos` (código HTTP, error y latencia).

El cuerpo va firmado con HMAC igual que el webhook entrante (`X-Firma`), con su propio secreto.
Para HTTP se usa `urllib` de la biblioteca estándar: un POST no justifica otra dependencia.
"""

from __future__ import annotations

import json
import time
import urllib.error
import urllib.request
from collections.abc import Callable
from dataclasses import dataclass
from datetime import datetime, timedelta
from typing import Any, Literal
from uuid import UUID

import psycopg
from psycopg.types.json import Jsonb
from pydantic import BaseModel

from app.config import Settings
from app.integrations import signing

EstadoEntrega = Literal["pendiente", "entregada", "fallida"]
USER_AGENT = "asistente-ia-webhooks/1"
MAX_ERROR_CHARS = 300


class Delivery(BaseModel):
    id: UUID
    borrador_id: UUID | None
    evento_id: UUID | None
    url: str
    formato: Literal["json", "slack"]
    payload: dict[str, Any]
    estado: EstadoEntrega
    intentos: int
    max_intentos: int
    proximo_intento_en: datetime
    ultimo_codigo: int | None
    ultimo_error: str | None
    creado_en: datetime
    entregado_en: datetime | None


class DeliveryAttempt(BaseModel):
    intento: int
    codigo: int | None
    error: str | None
    latencia_ms: int
    creado_en: datetime


def backoff(intento: int) -> timedelta:
    """Espera antes del siguiente intento: 1, 2, 4, 8... minutos (2^(intento-1))."""
    return timedelta(minutes=2 ** (intento - 1))


# --------------------------------------------------------------- el cuerpo


def slack_text(payload: dict[str, Any]) -> str:
    """Texto para un "incoming webhook" de Slack (acepta `{"text": ...}` con mrkdwn)."""
    lines = [
        f"*Borrador automático* · {payload['alarma']} en {payload['equipo']}"
        f" (prioridad {payload['prioridad']})",
        f"Lecturas: {payload['lecturas_texto']}",
        payload["resumen"],
        f"<{payload['url_bandeja']}|Revisar en la bandeja>",
    ]
    return "\n".join(line for line in lines if line)


def body_for(delivery: Delivery) -> bytes:
    """Los bytes exactos que se mandan (y se firman)."""
    content = (
        {"text": slack_text(delivery.payload)} if delivery.formato == "slack" else delivery.payload
    )
    return json.dumps(content, ensure_ascii=False, separators=(",", ":")).encode()


# --------------------------------------------------------------- envío HTTP


@dataclass
class SendResult:
    codigo: int | None  # None = no hubo respuesta HTTP (conexión, timeout)
    error: str | None


Sender = Callable[[str, bytes, dict[str, str], float], SendResult]


class _NoRedirect(urllib.request.HTTPRedirectHandler):
    """No se siguen redirecciones: un 3xx cuenta como fallo (el destino debe ser exacto)."""

    def redirect_request(self, *args, **kwargs):  # noqa: ANN002, ANN003
        return None


_opener = urllib.request.build_opener(_NoRedirect)


def http_send(url: str, body: bytes, headers: dict[str, str], timeout_s: float) -> SendResult:
    request = urllib.request.Request(url, data=body, headers=headers, method="POST")
    try:
        with _opener.open(request, timeout=timeout_s) as response:
            return SendResult(codigo=response.status, error=None)
    except urllib.error.HTTPError as exc:
        return SendResult(codigo=exc.code, error=f"HTTP {exc.code}")
    except (urllib.error.URLError, TimeoutError, ConnectionError, OSError) as exc:
        reason = getattr(exc, "reason", exc)
        return SendResult(codigo=None, error=str(reason)[:MAX_ERROR_CHARS])


# --------------------------------------------------------------- repositorio


class DeliveryRepository:
    def __init__(self, conn: psycopg.Connection) -> None:
        self.conn = conn

    def enqueue(
        self,
        *,
        borrador_id: UUID,
        evento_id: UUID | None,
        url: str,
        formato: str,
        payload: dict[str, Any],
        max_intentos: int,
    ) -> Delivery:
        row = self.conn.execute(
            "insert into entregas_webhook (borrador_id, evento_id, url, formato, payload,"
            " max_intentos) values (%s, %s, %s, %s, %s, %s) returning *",
            (borrador_id, evento_id, url, formato, Jsonb(payload), max_intentos),
        ).fetchone()
        return Delivery(**row)

    def get(self, delivery_id: UUID) -> Delivery | None:
        row = self.conn.execute(
            "select * from entregas_webhook where id = %s", (delivery_id,)
        ).fetchone()
        return Delivery(**row) if row else None

    def list(self, estado: EstadoEntrega | None = None, limit: int = 100) -> list[Delivery]:
        rows = self.conn.execute(
            "select * from entregas_webhook where %s::text is null or estado = %s"
            " order by creado_en desc limit %s",
            (estado, estado, limit),
        ).fetchall()
        return [Delivery(**row) for row in rows]

    def attempts(self, delivery_id: UUID) -> list[DeliveryAttempt]:
        rows = self.conn.execute(
            "select intento, codigo, error, latencia_ms, creado_en from entregas_intentos"
            " where entrega_id = %s order by id",
            (delivery_id,),
        ).fetchall()
        return [DeliveryAttempt(**row) for row in rows]

    def due(self, now: datetime, limit: int = 20) -> list[Delivery]:
        rows = self.conn.execute(
            "select * from entregas_webhook where estado = 'pendiente'"
            " and proximo_intento_en <= %s order by proximo_intento_en limit %s",
            (now, limit),
        ).fetchall()
        return [Delivery(**row) for row in rows]

    def record_attempt(
        self,
        delivery_id: UUID,
        *,
        intento: int,
        codigo: int | None,
        error: str | None,
        latencia_ms: int,
        estado: EstadoEntrega,
        proximo_intento_en: datetime,
        now: datetime,
    ) -> None:
        with self.conn.transaction():
            self.conn.execute(
                "insert into entregas_intentos (entrega_id, intento, codigo, error, latencia_ms)"
                " values (%s, %s, %s, %s, %s)",
                (delivery_id, intento, codigo, error, latencia_ms),
            )
            self.conn.execute(
                "update entregas_webhook set intentos = %s, estado = %s, ultimo_codigo = %s,"
                " ultimo_error = %s, proximo_intento_en = %s,"
                " entregado_en = case when %s = 'entregada' then %s else entregado_en end"
                " where id = %s",
                (intento, estado, codigo, error, proximo_intento_en, estado, now, delivery_id),
            )

    def retry(self, delivery_id: UUID, now: datetime) -> Delivery | None:
        """Una `fallida` vuelve a `pendiente` con intentos nuevos. None si no estaba fallida."""
        row = self.conn.execute(
            "update entregas_webhook set estado = 'pendiente', intentos = 0,"
            " proximo_intento_en = %s where id = %s and estado = 'fallida' returning *",
            (now, delivery_id),
        ).fetchone()
        return Delivery(**row) if row else None


# --------------------------------------------------------------- procesar las vencidas


def headers_for(settings: Settings, delivery: Delivery, body: bytes, now: datetime) -> dict:
    headers = {
        "Content-Type": "application/json; charset=utf-8",
        "User-Agent": USER_AGENT,
        "X-Entrega-Id": str(delivery.id),
    }
    if settings.webhook_secreto_salida is not None:
        secret = settings.webhook_secreto_salida.get_secret_value()
        headers[signing.SIGNATURE_HEADER] = signing.sign(secret, body, int(now.timestamp()))
    return headers


def process_due(
    repo: Any,
    settings: Settings,
    now: Callable[[], datetime],
    sender: Sender = http_send,
) -> int:
    """Intenta mandar las entregas vencidas. Devuelve cuántas intentó.

    `now` se inyecta: en las pruebas es un reloj falso que se adelanta a mano, así se prueba
    el backoff sin esperar minutos reales.
    """
    sent = 0
    for delivery in repo.due(now()):
        intento = delivery.intentos + 1
        body = body_for(delivery)
        started = time.perf_counter()
        result = sender(
            delivery.url,
            body,
            headers_for(settings, delivery, body, now()),
            settings.webhook_salida_timeout_s,
        )
        latencia_ms = int((time.perf_counter() - started) * 1000)
        ok = result.codigo is not None and 200 <= result.codigo < 300
        current = now()
        if ok:
            estado: EstadoEntrega = "entregada"
            proximo = current
        elif intento >= delivery.max_intentos:
            estado = "fallida"
            proximo = current
        else:
            estado = "pendiente"
            proximo = current + backoff(intento)
        repo.record_attempt(
            delivery.id,
            intento=intento,
            codigo=result.codigo,
            error=None if ok else (result.error or f"HTTP {result.codigo}"),
            latencia_ms=latencia_ms,
            estado=estado,
            proximo_intento_en=proximo,
            now=current,
        )
        sent += 1
    return sent
