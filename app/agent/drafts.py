"""Órdenes de trabajo en borrador (human-in-the-loop).

El agente solo puede crearlas. Confirmar o descartar es una acción de una persona (endpoints
de `app/routers/drafts.py`) y solo cambia el estado aquí, en Postgres: no se escribe en la base
de la planta. Integrar con un CMMS real queda fuera del alcance del proyecto.
"""

from datetime import datetime
from typing import Any, Literal
from uuid import UUID

import psycopg
from pydantic import BaseModel

Estado = Literal["borrador", "confirmada", "descartada"]
Origen = Literal["agente", "alarma_automatica"]


class AlarmaInfo(BaseModel):
    """Fase 10: el evento de alarma que originó un borrador automático."""

    severidad: str
    ocurrio_en: datetime
    lecturas: dict[str, float]
    eventos: int  # cuántos eventos quedaron ligados a este borrador (anti-ruido)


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
    # Fase 10: quién lo propuso y, si fue una alarma, el evento y sus lecturas.
    origen: Origen = "agente"
    evento_id: UUID | None = None
    alarma: AlarmaInfo | None = None


# El borrador con los datos de su evento de origen (si tiene) y cuántos eventos agrupa.
SELECT_SQL = (
    "select d.*, e.severidad as e_severidad, e.ocurrio_en as e_ocurrio_en,"
    "       e.lecturas as e_lecturas,"
    "       (select count(*) from eventos_alarma g where g.borrador_id = d.id) as e_eventos"
    " from ordenes_borrador d left join eventos_alarma e on e.id = d.evento_id"
)


def draft_from_row(row: dict[str, Any]) -> DraftOrder:
    fields = {k: v for k, v in row.items() if not k.startswith("e_")}
    if row.get("e_severidad") is not None:
        fields["alarma"] = AlarmaInfo(
            severidad=row["e_severidad"],
            ocurrio_en=row["e_ocurrio_en"],
            lecturas=row["e_lecturas"] or {},
            eventos=row["e_eventos"] or 0,
        )
    return DraftOrder(**fields)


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
        origen: Origen = "agente",
        evento_id: UUID | None = None,
    ) -> DraftOrder:
        row = self.conn.execute(
            "insert into ordenes_borrador (conversacion_id, fuente_id, equipo_codigo,"
            " equipo_verificado, tipo, descripcion, prioridad, codigo_alarma, justificacion,"
            " origen, evento_id)"
            " values (%s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s) returning id",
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
                origen,
                evento_id,
            ),
        ).fetchone()
        return self.get(row["id"])

    def find_open(self, equipo_codigo: str, codigo_alarma: str, hours: float) -> DraftOrder | None:
        """Fase 10 (anti-ruido): el borrador abierto más reciente del mismo equipo y alarma
        creado en las últimas `hours` horas, venga del agente o de una alarma."""
        row = self.conn.execute(
            "select id from ordenes_borrador where estado = 'borrador'"
            " and equipo_codigo = %s and codigo_alarma = %s"
            " and creado_en > now() - make_interval(secs => %s)"
            " order by creado_en desc limit 1",
            (equipo_codigo, codigo_alarma, hours * 3600),
        ).fetchone()
        return self.get(row["id"]) if row else None

    def create_unless_open(self, hours: float, **fields: Any) -> tuple[DraftOrder, bool]:
        """Crea el borrador automático solo si no hay uno abierto igual (anti-ruido).

        Revisar y crear van en una transacción con un advisory lock por equipo y alarma: si dos
        procesos llegan al mismo tiempo, el segundo espera al primero y encuentra su borrador.
        Devuelve (borrador, True si se creó) o (el que ya estaba, False).
        """
        key = f"antiruido|{fields['equipo_codigo']}|{fields['codigo_alarma']}"
        with self.conn.transaction():
            self.conn.execute("select pg_advisory_xact_lock(hashtextextended(%s, 0))", (key,))
            existing = self.find_open(fields["equipo_codigo"], fields["codigo_alarma"], hours)
            if existing is not None:
                return existing, False
            return self.create(**fields), True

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
        row = self.conn.execute(f"{SELECT_SQL} where d.id = %s", (draft_id,)).fetchone()
        return draft_from_row(row) if row else None

    def list(self, estado: Estado | None = None, limit: int = 100) -> list[DraftOrder]:
        rows = self.conn.execute(
            f"{SELECT_SQL} where %s::text is null or d.estado = %s"
            " order by d.creado_en desc limit %s",
            (estado, estado, limit),
        ).fetchall()
        return [draft_from_row(row) for row in rows]

    def resolve(self, draft_id: UUID, estado: Estado, resuelto_por: str) -> DraftOrder | None:
        """Confirma o descarta. Solo si sigue en borrador; si no, devuelve None."""
        row = self.conn.execute(
            "update ordenes_borrador set estado = %s, resuelto_en = now(), resuelto_por = %s"
            " where id = %s and estado = 'borrador' returning id",
            (estado, resuelto_por, draft_id),
        ).fetchone()
        return self.get(row["id"]) if row else None
