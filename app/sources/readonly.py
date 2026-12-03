"""Lectura de bases SQLite SIEMPRE en modo solo lectura.

`mode=ro` en la URI hace que SQLite rechace cualquier escritura (INSERT, UPDATE, DELETE, DDL)
con "attempt to write a readonly database", sin importar qué SQL se mande. Es la segunda capa
de la regla de solo lectura; la primera (revisar el SQL) llega con el agente en la fase 4.
"""

import sqlite3
from pathlib import Path
from typing import Any

from pydantic import BaseModel

SAMPLE_ROWS = 5


class Column(BaseModel):
    nombre: str
    tipo: str


class TableSchema(BaseModel):
    nombre: str
    columnas: list[Column]
    num_filas: int
    muestra: list[dict[str, Any]]


def open_readonly(path: Path) -> sqlite3.Connection:
    """Abre `path` en modo solo lectura. Falla si el archivo no existe (no lo crea).

    `as_uri()` convierte la ruta en `file:///C:/...` con espacios y acentos escapados.
    """
    return sqlite3.connect(f"{path.resolve().as_uri()}?mode=ro", uri=True)


def quote_identifier(name: str) -> str:
    """Pone un nombre de tabla o columna entre comillas dobles para usarlo en SQL."""
    return '"' + name.replace('"', '""') + '"'


def list_tables(conn: sqlite3.Connection) -> list[str]:
    rows = conn.execute(
        "select name from sqlite_master where type = 'table' and name not like 'sqlite_%' "
        "order by name"
    ).fetchall()
    return [row[0] for row in rows]


def count_tables(path: Path) -> int:
    conn = open_readonly(path)
    try:
        return len(list_tables(conn))
    finally:
        conn.close()


def _json_value(value: Any) -> Any:
    """Los BLOB no se pueden mandar como JSON; se describen en lugar de mostrarse."""
    if isinstance(value, bytes):
        return f"<BLOB de {len(value)} bytes>"
    return value


def read_schema(path: Path, sample_rows: int = SAMPLE_ROWS) -> list[TableSchema]:
    """Tablas, columnas con tipo, número de filas y hasta `sample_rows` filas de muestra."""
    conn = open_readonly(path)
    try:
        tables: list[TableSchema] = []
        for table in list_tables(conn):
            quoted = quote_identifier(table)
            # table_info solo lee el esquema; cada fila es (cid, name, type, notnull, ...).
            info = conn.execute(f"pragma table_info({quoted})").fetchall()
            columns = [Column(nombre=row[1], tipo=row[2] or "") for row in info]
            num_rows = conn.execute(f"select count(*) from {quoted}").fetchone()[0]
            cursor = conn.execute(f"select * from {quoted} limit ?", (sample_rows,))
            names = [description[0] for description in cursor.description]
            sample = [
                {name: _json_value(value) for name, value in zip(names, row, strict=True)}
                for row in cursor.fetchall()
            ]
            tables.append(
                TableSchema(nombre=table, columnas=columns, num_filas=num_rows, muestra=sample)
            )
        return tables
    finally:
        conn.close()
