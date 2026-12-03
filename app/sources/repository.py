"""Registro de fuentes de datos en Postgres (tabla `fuentes_datos`).

El repositorio recibe la conexión desde fuera; en las pruebas se reemplaza por uno en memoria.
"""

from datetime import datetime
from typing import Literal
from uuid import UUID

import psycopg
from pydantic import BaseModel, Field


class Source(BaseModel):
    id: UUID
    nombre: str
    tipo: Literal["ejemplo", "subida"]
    formato_original: Literal["sqlite", "csv", "xlsx"]
    # Ruta relativa a DATA_DIR. exclude=True: es interna y no sale en las respuestas de la API.
    ruta_archivo: str = Field(exclude=True)
    tamano_bytes: int
    num_tablas: int
    creado_en: datetime


class SourceRepository:
    def __init__(self, conn: psycopg.Connection) -> None:
        self.conn = conn

    def list_all(self) -> list[Source]:
        rows = self.conn.execute("select * from fuentes_datos order by creado_en").fetchall()
        return [Source(**row) for row in rows]

    def get(self, source_id: UUID) -> Source | None:
        row = self.conn.execute(
            "select * from fuentes_datos where id = %s", (source_id,)
        ).fetchone()
        return Source(**row) if row else None

    def get_by_path(self, ruta_archivo: str) -> Source | None:
        row = self.conn.execute(
            "select * from fuentes_datos where ruta_archivo = %s", (ruta_archivo,)
        ).fetchone()
        return Source(**row) if row else None

    def create(
        self,
        *,
        source_id: UUID,
        nombre: str,
        tipo: str,
        formato_original: str,
        ruta_archivo: str,
        tamano_bytes: int,
        num_tablas: int,
    ) -> Source:
        row = self.conn.execute(
            "insert into fuentes_datos"
            " (id, nombre, tipo, formato_original, ruta_archivo, tamano_bytes, num_tablas)"
            " values (%s, %s, %s, %s, %s, %s, %s) returning *",
            (source_id, nombre, tipo, formato_original, ruta_archivo, tamano_bytes, num_tablas),
        ).fetchone()
        return Source(**row)

    def delete(self, source_id: UUID) -> None:
        self.conn.execute("delete from fuentes_datos where id = %s", (source_id,))
