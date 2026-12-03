"""Aplica las migraciones SQL de `migrations/` que todavía no se hayan aplicado.

Cada archivo `NNN_nombre.sql` se ejecuta una sola vez, en orden, dentro de una transacción.
La tabla `schema_migrations` guarda cuáles ya se aplicaron. Si un archivo falla, su
transacción se revierte y la app no arranca con un esquema a medias.
"""

import logging
from pathlib import Path

import psycopg

logger = logging.getLogger(__name__)

MIGRATIONS_DIR = Path(__file__).resolve().parent.parent / "migrations"


def apply_migrations(conn: psycopg.Connection, folder: Path = MIGRATIONS_DIR) -> list[str]:
    """Aplica las migraciones pendientes y devuelve los nombres de las que aplicó.

    `conn` debe usar `row_factory=dict_row` (como las conexiones de `app.db`).
    """
    conn.execute(
        "create table if not exists schema_migrations ("
        " version text primary key,"
        " aplicada_en timestamptz not null default now())"
    )
    applied = {row["version"] for row in conn.execute("select version from schema_migrations")}

    new: list[str] = []
    for path in sorted(folder.glob("*.sql")):
        version = path.stem
        if version in applied:
            continue
        # Sin parámetros, psycopg manda el archivo tal cual y Postgres acepta varias sentencias.
        with conn.transaction():
            conn.execute(path.read_text(encoding="utf-8"))
            conn.execute("insert into schema_migrations (version) values (%s)", (version,))
        logger.info("Migración aplicada: %s", version)
        new.append(version)
    return new
