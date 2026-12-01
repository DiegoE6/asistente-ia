"""Conexión a Postgres (datos de la app y embeddings)."""

import psycopg

from app.config import get_settings


def check_database() -> bool:
    """Devuelve True si Postgres responde. Se usa en /health."""
    try:
        with psycopg.connect(get_settings().database_url, connect_timeout=2) as conn:
            conn.execute("SELECT 1")
        return True
    except psycopg.Error:
        return False
