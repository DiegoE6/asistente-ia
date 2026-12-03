"""Órdenes de trabajo en borrador (human-in-the-loop).

El agente solo puede crearlas. Confirmar o descartar es una acción de una persona (endpoints
de `app/routers/drafts.py`) y solo cambia el estado aquí, en Postgres: no se escribe en la base
de la planta. Integrar con un CMMS real queda fuera del alcance del proyecto.
"""

from datetime import datetime
from typing import Literal
from uuid import UUID

import psycopg
from pydantic import BaseModel

Estado = Literal["borrador", "confirmada", "descartada"]


class DraftOrder(BaseModel):
    id: UUID
    conversacion_id: UUID | None
    fuente_id: UUID | None
    equipo_codigo: str
    equipo_verificado: bool
    tipo: Literal["correctiva", "preventiva", "predictiva"]
    descripcion: str
    prioridad: Literal["baja", "media", "alta", "critica"]
    codigo_alarma: str | None
    justificacion: str
    estado: Estado
    creado_en: datetime
    resuelto_en: datetime | None
    resuelto_por: str | None
    comentario: str | None = None  # fase 5: quien aprueba o rechaza puede explicar por qué


class DraftRepository:
    def __init__(self, conn: psycopg.Connection) -> None:
        self.conn = conn

    def create(
        self,
        *,
        conversacion_id: UUID | None,
        fuente_id: UUID | None,
        equipo_codigo: str,
        equipo_verificado: bool,
        tipo: str,
        descripcion: str,
        prioridad: str,
        codigo_alarma: str | None,
        justificacion: str,
    ) -> DraftOrder:
        row = self.conn.execute(
            "insert into ordenes_borrador (conversacion_id, fuente_id, equipo_codigo,"
            " equipo_verificado, tipo, descripcion, prioridad, codigo_alarma, justificacion)"
            " values (%s, %s, %s, %s, %s, %s, %s, %s, %s) returning *",
            (
                conversacion_id,
                fuente_id,
                equipo_codigo,
                equipo_verificado,
                tipo,
                descripcion,
                prioridad,
                codigo_alarma,
                justificacion,
            ),
        ).fetchone()
        return DraftOrder(**row)

    def create_resolved(
        self,
        *,
        id: UUID,
        estado: Estado,
        resuelto_por: str,
        comentario: str | None,
        conversacion_id: UUID | None,
        fuente_id: UUID | None,
        equipo_codigo: str,
        equipo_verificado: bool,
        tipo: str,
        descripcion: str,
        prioridad: str,
        codigo_alarma: str | None,
        justificacion: str,
    ) -> DraftOrder:
        """Fase 5: guarda una orden ya aprobada o rechazada por una persona (después del
        interrupt del grafo). El id viene de la propuesta: si el nodo se repite al reanudar,
        `on conflict do nothing` evita guardarla dos veces."""
        self.conn.execute(
            "insert into ordenes_borrador (id, conversacion_id, fuente_id, equipo_codigo,"
            " equipo_verificado, tipo, descripcion, prioridad, codigo_alarma, justificacion,"
            " estado, resuelto_en, resuelto_por, comentario)"
            " values (%s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, now(), %s, %s)"
            " on conflict (id) do nothing",
            (
                id,
                conversacion_id,
                fuente_id,
                equipo_codigo,
                equipo_verificado,
                tipo,
                descripcion,
                prioridad,
                codigo_alarma,
                justificacion,
                estado,
                resuelto_por,
                comentario,
            ),
        )
        return self.get(id)

    def get(self, draft_id: UUID) -> DraftOrder | None:
        row = self.conn.execute(
            "select * from ordenes_borrador where id = %s", (draft_id,)
        ).fetchone()
        return DraftOrder(**row) if row else None

    def list(self, estado: Estado | None = None, limit: int = 100) -> list[DraftOrder]:
        rows = self.conn.execute(
            "select * from ordenes_borrador where %s::text is null or estado = %s"
            " order by creado_en desc limit %s",
            (estado, estado, limit),
        ).fetchall()
        return [DraftOrder(**row) for row in rows]

    def resolve(self, draft_id: UUID, estado: Estado, resuelto_por: str) -> DraftOrder | None:
        """Confirma o descarta. Solo si sigue en borrador; si no, devuelve None."""
        row = self.conn.execute(
            "update ordenes_borrador set estado = %s, resuelto_en = now(), resuelto_por = %s"
            " where id = %s and estado = 'borrador' returning *",
            (estado, resuelto_por, draft_id),
        ).fetchone()
        return DraftOrder(**row) if row else None
