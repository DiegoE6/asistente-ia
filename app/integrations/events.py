"""Eventos de alarma que manda el sistema de la planta (SCADA/PLC) por webhook.

El payload se valida con formatos estrictos: códigos con regex, lecturas con rango y ningún
campo de texto libre. `extra="forbid"` rechaza cualquier campo que no esté en el modelo: así
nada que escriba el emisor (o un atacante) llega al modelo como texto.

La tabla `eventos_alarma` es también la cola de trabajo: el endpoint inserta en `recibido` y
el hilo de integraciones toma los pendientes con `FOR UPDATE SKIP LOCKED` (si hubiera dos
procesos, cada uno toma un evento distinto y ninguno espera al otro).
"""

from __future__ import annotations

import hashlib
from datetime import UTC, datetime, timedelta
from typing import Annotated, Any, Literal
from uuid import UUID

import psycopg
from psycopg.types.json import Jsonb
from pydantic import AwareDatetime, BaseModel, ConfigDict, Field

Severidad = Literal["baja", "media", "alta"]
EstadoEvento = Literal["recibido", "procesando", "borrador_creado", "sin_accion", "error"]

# Rangos físicos razonables: un valor fuera de rango es un error del sensor o del emisor.
Lectura = Annotated[float, Field(allow_inf_nan=False)]
MAX_FUTURO = timedelta(minutes=5)
MAX_ANTIGUEDAD = timedelta(hours=24)


class Lecturas(BaseModel):
    model_config = ConfigDict(extra="forbid")

    vibracion_mm_s: Lectura | None = Field(default=None, ge=0, le=100)
    temperatura_c: Lectura | None = Field(default=None, ge=-40, le=400)
    presion_bar: Lectura | None = Field(default=None, ge=0, le=1000)
    corriente_a: Lectura | None = Field(default=None, ge=0, le=2000)

    def as_dict(self) -> dict[str, float]:
        return self.model_dump(exclude_none=True)


class AlarmEvent(BaseModel):
    """El cuerpo de `POST /v1/webhooks/alarmas`."""

    model_config = ConfigDict(extra="forbid")

    evento_id: str = Field(
        pattern=r"^[A-Za-z0-9_-]{8,64}$",
        description="Id único del evento en el emisor (idempotencia)",
        examples=["scada-20261207-000123"],
    )
    equipo_codigo: str = Field(pattern=r"^[A-Z]{2,4}-\d{2,3}$", examples=["EX-03"])
    codigo_alarma: str = Field(pattern=r"^E-\d{3}$", examples=["E-214"])
    ocurrio_en: AwareDatetime = Field(
        description="Con zona horaria, p. ej. 2026-12-07T10:32:05-06:00"
    )
    severidad: Severidad
    lecturas: Lecturas = Field(default_factory=Lecturas)


# Nombre y unidad de cada lectura, para textos armados por el código.
LECTURA_LABELS = {
    "vibracion_mm_s": ("vibración", "mm/s"),
    "temperatura_c": ("temperatura", "°C"),
    "presion_bar": ("presión", "bar"),
    "corriente_a": ("corriente", "A"),
}


def format_lecturas(lecturas: dict[str, float]) -> str:
    """'vibración 8.2 mm/s, temperatura 92 °C' (o 'sin lecturas')."""
    parts = [
        f"{LECTURA_LABELS[key][0]} {value:g} {LECTURA_LABELS[key][1]}"
        for key, value in lecturas.items()
        if key in LECTURA_LABELS
    ]
    return ", ".join(parts) if parts else "sin lecturas"


def check_time_window(event: AlarmEvent, now: datetime) -> str | None:
    """Un error si `ocurrio_en` está en el futuro (más de 5 min) o tiene más de 24 h."""
    if event.ocurrio_en > now + MAX_FUTURO:
        return "ocurrio_en está en el futuro."
    if event.ocurrio_en < now - MAX_ANTIGUEDAD:
        return "ocurrio_en tiene más de 24 horas."
    return None


def body_hash(body: bytes) -> str:
    return hashlib.sha256(body).hexdigest()


class StoredEvent(BaseModel):
    id: UUID
    evento_id: str
    cuerpo_sha256: str
    equipo_codigo: str
    codigo_alarma: str
    severidad: Severidad
    ocurrio_en: datetime
    lecturas: dict[str, float]
    fuente_id: UUID | None
    estado: EstadoEvento
    motivo: str | None
    usa_ia: bool
    borrador_id: UUID | None
    conversacion_id: UUID | None
    costo_usd: float
    trace_id: str | None
    recibido_en: datetime
    procesado_en: datetime | None


class EventRepository:
    def __init__(self, conn: psycopg.Connection) -> None:
        self.conn = conn

    def insert_if_new(
        self,
        event: AlarmEvent,
        cuerpo_sha256: str,
        fuente_id: UUID | None,
        trace_id: str | None,
    ) -> tuple[StoredEvent, bool]:
        """Guarda el evento si su `evento_id` no existe. Devuelve (evento, True si es nuevo);
        si ya existía, (el primero, False). `on conflict do nothing` lo hace atómico: dos
        peticiones iguales al mismo tiempo no crean dos filas."""
        row = self.conn.execute(
            "insert into eventos_alarma (evento_id, cuerpo_sha256, equipo_codigo,"
            " codigo_alarma, severidad, ocurrio_en, lecturas, fuente_id, trace_id)"
            " values (%s, %s, %s, %s, %s, %s, %s, %s, %s)"
            " on conflict (evento_id) do nothing returning *",
            (
                event.evento_id,
                cuerpo_sha256,
                event.equipo_codigo,
                event.codigo_alarma,
                event.severidad,
                event.ocurrio_en,
                Jsonb(event.lecturas.as_dict()),
                fuente_id,
                trace_id,
            ),
        ).fetchone()
        if row is not None:
            return StoredEvent(**row), True
        existing = self.conn.execute(
            "select * from eventos_alarma where evento_id = %s", (event.evento_id,)
        ).fetchone()
        return StoredEvent(**existing), False

    def get(self, event_id: UUID) -> StoredEvent | None:
        row = self.conn.execute(
            "select * from eventos_alarma where id = %s", (event_id,)
        ).fetchone()
        return StoredEvent(**row) if row else None

    def list(self, estado: EstadoEvento | None = None, limit: int = 100) -> list[StoredEvent]:
        rows = self.conn.execute(
            "select * from eventos_alarma where %s::text is null or estado = %s"
            " order by recibido_en desc limit %s",
            (estado, estado, limit),
        ).fetchall()
        return [StoredEvent(**row) for row in rows]

    def claim_next(self) -> StoredEvent | None:
        """Toma el evento `recibido` más viejo y lo pasa a `procesando`."""
        row = self.conn.execute(
            "update eventos_alarma set estado = 'procesando'"
            " where id = (select id from eventos_alarma where estado = 'recibido'"
            "             order by recibido_en limit 1 for update skip locked)"
            " returning *"
        ).fetchone()
        return StoredEvent(**row) if row else None

    def set_conversation(self, event_id: UUID, conversacion_id: UUID) -> None:
        self.conn.execute(
            "update eventos_alarma set conversacion_id = %s where id = %s",
            (conversacion_id, event_id),
        )

    def finish(
        self,
        event_id: UUID,
        estado: EstadoEvento,
        *,
        motivo: str | None = None,
        borrador_id: UUID | None = None,
        usa_ia: bool = False,
        costo_usd: float = 0.0,
    ) -> StoredEvent:
        row = self.conn.execute(
            "update eventos_alarma set estado = %s, motivo = %s, borrador_id = %s,"
            " usa_ia = %s, costo_usd = %s, procesado_en = now() where id = %s returning *",
            (estado, motivo, borrador_id, usa_ia, costo_usd, event_id),
        ).fetchone()
        return StoredEvent(**row)

    def mark_interrupted(self) -> int:
        """Al arrancar: los que quedaron en `procesando` (la app se apagó a la mitad) pasan a
        `error`. No se reprocesan para no cobrar el diagnóstico dos veces."""
        cursor = self.conn.execute(
            "update eventos_alarma set estado = 'error', procesado_en = now(),"
            " motivo = 'Interrumpido: la app se detuvo mientras se procesaba.'"
            " where estado = 'procesando'"
        )
        return cursor.rowcount

    def count_ai_today(self, timezone: str) -> int:
        """Eventos con diagnóstico de IA del día en curso, en la zona horaria de la planta."""
        row = self.conn.execute(
            "select count(*) as n from eventos_alarma where usa_ia"
            " and (recibido_en at time zone %s)::date = (now() at time zone %s)::date",
            (timezone, timezone),
        ).fetchone()
        return int(row["n"])


def event_status(event: StoredEvent) -> dict[str, Any]:
    """Lo que responde el webhook: el estado del evento (nuevo o repetido)."""
    return {
        "id": str(event.id),
        "evento_id": event.evento_id,
        "estado": event.estado,
        "motivo": event.motivo,
        "borrador_id": str(event.borrador_id) if event.borrador_id else None,
        "recibido_en": event.recibido_en.astimezone(UTC).isoformat(),
    }
