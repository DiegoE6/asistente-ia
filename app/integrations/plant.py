"""Equipo y alarma de un evento, leídos de la base de la planta en modo solo lectura.

Sirve para dos cosas: rechazar (422) un evento cuyo equipo o alarma no existen, y armar el
borrador con datos de la planta (nombre del equipo, criticidad, descripción de la alarma) en
vez de texto del payload.
"""

import sqlite3
from contextlib import closing
from dataclasses import dataclass
from pathlib import Path
from typing import Protocol
from uuid import UUID

from app.config import Settings
from app.examples import EXAMPLE_PLANT
from app.sources.readonly import list_tables, open_readonly
from app.sources.repository import Source


class PlantError(Exception):
    """El evento no corresponde a la planta (equipo o alarma desconocidos, base sin tablas)."""


@dataclass(frozen=True)
class AlarmContext:
    equipo_codigo: str
    equipo_nombre: str | None
    modelo: str | None
    criticidad: str | None
    alarma_descripcion: str | None
    alarma_severidad: str | None


class SourceLookup(Protocol):
    def get(self, source_id: UUID) -> Source | None: ...
    def get_by_path(self, path: str) -> Source | None: ...


def resolve_source(settings: Settings, sources: SourceLookup) -> tuple[Source, Path]:
    """La base de las alarmas: WEBHOOK_FUENTE_ID o, si está vacío, la planta de ejemplo."""
    configured = settings.webhook_fuente_id.strip()
    if configured:
        try:
            source = sources.get(UUID(configured))
        except ValueError as exc:
            raise PlantError("WEBHOOK_FUENTE_ID no es un id válido (UUID).") from exc
    else:
        source = sources.get_by_path(EXAMPLE_PLANT)
    if source is None:
        raise PlantError("La base configurada para las alarmas no está registrada.")
    path = settings.data_dir / source.ruta_archivo
    if not path.exists():
        raise PlantError("El archivo de la base configurada para las alarmas no existe.")
    return source, path


def lookup_alarm(path: Path, equipo_codigo: str, codigo_alarma: str) -> AlarmContext:
    """El equipo (obligatorio, tabla `equipos`) y la alarma (tabla `catalogo_alarmas`, si la
    base la tiene: debe ser del modelo del equipo). Lanza `PlantError` si algo no cuadra."""
    with closing(open_readonly(path)) as conn:
        conn.row_factory = sqlite3.Row
        tables = {name.lower() for name in list_tables(conn)}
        if "equipos" not in tables:
            raise PlantError("La base no tiene tabla `equipos` para validar el equipo.")
        try:
            equipo = conn.execute(
                "select codigo, nombre, modelo, criticidad from equipos"
                " where upper(codigo) = upper(?) limit 1",
                (equipo_codigo,),
            ).fetchone()
        except sqlite3.Error as exc:
            raise PlantError("La tabla `equipos` no tiene las columnas esperadas.") from exc
        if equipo is None:
            raise PlantError(f"El equipo {equipo_codigo} no existe en la planta.")
        alarma = None
        if "catalogo_alarmas" in tables:
            alarma = conn.execute(
                "select codigo, modelo, descripcion, severidad from catalogo_alarmas"
                " where upper(codigo) = upper(?) limit 1",
                (codigo_alarma,),
            ).fetchone()
            if alarma is None:
                raise PlantError(f"La alarma {codigo_alarma} no está en el catálogo.")
            if equipo["modelo"] and alarma["modelo"] and alarma["modelo"] != equipo["modelo"]:
                raise PlantError(
                    f"La alarma {codigo_alarma} es del modelo {alarma['modelo']}, no del"
                    f" {equipo['modelo']} ({equipo['codigo']})."
                )
    return AlarmContext(
        equipo_codigo=equipo["codigo"],
        equipo_nombre=equipo["nombre"],
        modelo=equipo["modelo"],
        criticidad=equipo["criticidad"],
        alarma_descripcion=alarma["descripcion"] if alarma else None,
        alarma_severidad=alarma["severidad"] if alarma else None,
    )
