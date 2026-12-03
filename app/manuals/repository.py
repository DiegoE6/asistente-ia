"""Registro de manuales y del texto de sus páginas en Postgres.

El repositorio recibe la conexión desde fuera; en las pruebas se reemplaza por uno en memoria.
"""

from datetime import datetime
from typing import Literal
from uuid import UUID

import psycopg
from pydantic import BaseModel, Field

from app.manuals.extract import PageText


class Manual(BaseModel):
    id: UUID
    nombre_archivo: str
    equipo_modelo: str | None
    idioma: str | None
    num_paginas: int
    paginas_sin_texto: int  # cuántas páginas requieren OCR
    # Ruta relativa a DATA_DIR. exclude=True: es interna y no sale en las respuestas de la API.
    ruta_archivo: str = Field(exclude=True)
    creado_en: datetime


class ManualPage(BaseModel):
    manual_id: UUID
    numero_pagina: int
    texto: str
    requiere_ocr: bool
    origen_texto: Literal["pdf", "ocr"] = "pdf"  # 'ocr' = transcrito con la visión de Claude


class ManualRepository:
    def __init__(self, conn: psycopg.Connection) -> None:
        self.conn = conn

    def list_all(self) -> list[Manual]:
        rows = self.conn.execute("select * from manuales order by creado_en").fetchall()
        return [Manual(**row) for row in rows]

    def get(self, manual_id: UUID) -> Manual | None:
        row = self.conn.execute("select * from manuales where id = %s", (manual_id,)).fetchone()
        return Manual(**row) if row else None

    def get_by_path(self, ruta_archivo: str) -> Manual | None:
        row = self.conn.execute(
            "select * from manuales where ruta_archivo = %s", (ruta_archivo,)
        ).fetchone()
        return Manual(**row) if row else None

    def create(
        self,
        *,
        manual_id: UUID,
        nombre_archivo: str,
        equipo_modelo: str | None,
        idioma: str | None,
        ruta_archivo: str,
        pages: list[PageText],
    ) -> Manual:
        """Guarda el manual y todas sus páginas en la misma transacción."""
        with self.conn.transaction():
            row = self.conn.execute(
                "insert into manuales (id, nombre_archivo, equipo_modelo, idioma, num_paginas,"
                " paginas_sin_texto, ruta_archivo) values (%s, %s, %s, %s, %s, %s, %s)"
                " returning *",
                (
                    manual_id,
                    nombre_archivo,
                    equipo_modelo,
                    idioma,
                    len(pages),
                    sum(page.requiere_ocr for page in pages),
                    ruta_archivo,
                ),
            ).fetchone()
            with self.conn.cursor() as cursor:
                cursor.executemany(
                    "insert into paginas_manual (manual_id, numero_pagina, texto, requiere_ocr)"
                    " values (%s, %s, %s, %s)",
                    [(manual_id, p.numero_pagina, p.texto, p.requiere_ocr) for p in pages],
                )
        return Manual(**row)

    def get_page(self, manual_id: UUID, numero_pagina: int) -> ManualPage | None:
        row = self.conn.execute(
            "select * from paginas_manual where manual_id = %s and numero_pagina = %s",
            (manual_id, numero_pagina),
        ).fetchone()
        return ManualPage(**row) if row else None

    def list_pages(self, manual_id: UUID) -> list[ManualPage]:
        rows = self.conn.execute(
            "select * from paginas_manual where manual_id = %s order by numero_pagina",
            (manual_id,),
        ).fetchall()
        return [ManualPage(**row) for row in rows]

    def pages_requiring_ocr(self, manual_id: UUID, limit: int) -> list[int]:
        """Números de las páginas pendientes de OCR, en orden, hasta `limit`."""
        rows = self.conn.execute(
            "select numero_pagina from paginas_manual where manual_id = %s and requiere_ocr"
            " order by numero_pagina limit %s",
            (manual_id, limit),
        ).fetchall()
        return [row["numero_pagina"] for row in rows]

    def save_ocr_text(self, manual_id: UUID, numero_pagina: int, texto: str) -> None:
        """Guarda el texto transcrito y recalcula cuántas páginas siguen sin texto."""
        self.conn.execute(
            "update paginas_manual set texto = %s, requiere_ocr = false, origen_texto = 'ocr'"
            " where manual_id = %s and numero_pagina = %s",
            (texto, manual_id, numero_pagina),
        )
        self.conn.execute(
            "update manuales set paginas_sin_texto = (select count(*) from paginas_manual"
            " where manual_id = %s and requiere_ocr) where id = %s",
            (manual_id, manual_id),
        )

    def delete(self, manual_id: UUID) -> None:
        """Borra el manual; sus páginas se borran solas por el `on delete cascade`."""
        self.conn.execute("delete from manuales where id = %s", (manual_id,))
