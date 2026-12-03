"""Conexión a Postgres (datos de la app y embeddings)."""

from collections.abc import Iterator

import psycopg
from psycopg.rows import dict_row

from app.config import get_settings


def connect(url: str | None = None, *, autocommit: bool = False) -> psycopg.Connection:
    """Abre una conexión nueva. Las filas llegan como diccionarios: `row["nombre"]`.

    `url` permite usar otra base (las pruebas live usan `asistente_test`). Con `autocommit`
    cada sentencia se guarda al momento: lo usa el agente para no perder mensajes si el
    stream se corta.
    """
    return psycopg.connect(
        url or get_settings().database_url,
        row_factory=dict_row,
        connect_timeout=5,
        autocommit=autocommit,
    )


def get_db() -> Iterator[psycopg.Connection]:
    """Dependencia de FastAPI: una conexión por petición.

    Al salir del `with`, psycopg hace commit si todo salió bien o rollback si hubo un error.
    """
    with connect() as conn:
        yield conn


def check_database() -> bool:
    """Devuelve True si Postgres responde. Se usa en /health."""
    try:
        with psycopg.connect(get_settings().database_url, connect_timeout=2) as conn:
            conn.execute("SELECT 1")
        return True
    except psycopg.Error:
        return False
