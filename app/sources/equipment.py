"""Datos de un equipo para la interfaz (el chip del equipo en el chat), en solo lectura.

Las bases que sube el usuario no siempre tienen una tabla `equipos` con estas columnas; en ese
caso no hay datos y la interfaz muestra solo el código.
"""

import sqlite3
from contextlib import closing
from pathlib import Path

from pydantic import BaseModel

from app.sources.readonly import open_readonly


class Equipment(BaseModel):
    codigo: str
    nombre: str | None
    tipo: str | None
    modelo: str | None
    linea: str | None
    area: str | None


def find_equipment(path: Path, code: str) -> Equipment | None:
    """El equipo con ese código (sin distinguir mayúsculas), o None si no hay forma de saberlo."""
    try:
        with closing(open_readonly(path)) as conn:
            conn.row_factory = sqlite3.Row
            row = conn.execute(
                "select codigo, nombre, tipo, modelo, linea, area from equipos"
                " where upper(codigo) = upper(?) limit 1",
                (code,),
            ).fetchone()
    except sqlite3.Error:  # sin tabla `equipos` o sin alguna de esas columnas
        return None
    return Equipment(**dict(row)) if row else None
