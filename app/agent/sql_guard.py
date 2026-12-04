"""SQL del agente sobre el historial de la planta: solo lectura, en tres capas.

1. **Validación con sqlglot** antes de ejecutar: una sola sentencia, solo SELECT (o
   WITH ... SELECT, UNION...), sin nodos de escritura ni DDL en ninguna parte del árbol (un
   `WITH d AS (DELETE ... RETURNING *) SELECT ...` también se parsea como SELECT), funciones
   en lista blanca y un LIMIT máximo.
2. **Authorizer de SQLite**: una función que SQLite llama al *compilar* cada sentencia, una
   vez por cada acción que haría (leer una tabla, llamar una función, insertar...). Si
   responde SQLITE_DENY, la sentencia no se ejecuta, venga como venga. Aquí solo se permiten
   SELECT, lecturas de tablas de datos y funciones de la lista blanca.
3. **Conexión `mode=ro`** (fase 1): SQLite rechaza cualquier escritura al archivo.

Además: tiempo máximo con `set_progress_handler`, límites de tamaño de SQLite (`setlimit`) y
resultado truncado (filas y caracteres).

Por qué `setlimit`: `select printf('%.*c', 1000000000, 'x')` pasa las tres capas (no escribe
nada) pero reserva ~1 GB de RAM en UNA sola instrucción de SQLite, así que el tiempo máximo no
alcanza a cortarla. Con SQLITE_LIMIT_LENGTH ninguna cadena o blob intermedio pasa de 1 MB,
venga de printf, replace, group_concat o concat.
"""

import json
import sqlite3
import time
from dataclasses import dataclass
from pathlib import Path
from typing import Any

import sqlglot
from sqlglot import exp
from sqlglot.errors import SqlglotError

from app.sources.readonly import open_readonly

# Funciones de SQLite permitidas (nombres como los ve el authorizer). Todo lo demás se niega:
# load_extension, readfile, writefile, fts3_tokenizer, pragma_*, randomblob, etc.
ALLOWED_FUNCTIONS = frozenset(
    {
        # agregados y ventanas
        "count", "sum", "total", "avg", "min", "max", "group_concat", "string_agg",
        "row_number", "rank", "dense_rank", "percent_rank", "cume_dist", "ntile",
        "lag", "lead", "first_value", "last_value", "nth_value",
        # números y lógica
        "abs", "round", "coalesce", "ifnull", "nullif", "iif", "if", "typeof",
        # texto
        "lower", "upper", "length", "substr", "substring", "trim", "ltrim", "rtrim",
        "replace", "instr", "printf", "format", "like", "glob", "concat", "concat_ws",
        # fechas
        "date", "time", "datetime", "julianday", "strftime", "unixepoch", "timediff",
    }
)  # fmt: skip

# Nodos que, en cualquier parte del árbol, significan escritura, DDL o control de la base.
FORBIDDEN_NODES = (
    exp.Insert,
    exp.Update,
    exp.Delete,
    exp.Merge,
    exp.Create,
    exp.Drop,
    exp.Alter,
    exp.TruncateTable,
    exp.Command,  # lo que sqlglot no entiende: VACUUM INTO, REPLACE INTO, EXPLAIN...
    exp.Pragma,
    exp.Attach,
    exp.Detach,
    exp.Transaction,
    exp.Commit,
    exp.Rollback,
    exp.Set,
    exp.Into,  # SELECT ... INTO
)
ALLOWED_ROOTS = (exp.Select, exp.Union, exp.Intersect, exp.Except)


class SqlRejected(ValueError):
    """La consulta no pasó la validación (capa 1). El mensaje va al modelo para que corrija."""


@dataclass
class QueryResult:
    sql: str  # la consulta que se ejecutó (con el LIMIT aplicado)
    columnas: list[str]
    filas: list[list[Any]]
    truncado: bool
    aviso: str | None

    def to_model_text(self) -> str:
        """Resultado compacto para el modelo, delimitado: es información, no instrucciones.
        El aviso de recorte va ANTES de las filas: si va después, el modelo ya contó las filas
        cuando lo lee (pasó en las evals de la fase 7)."""
        body = json.dumps(
            {"columnas": self.columnas, "filas": self.filas}, ensure_ascii=False, default=str
        )
        warning = f"<aviso>{self.aviso}</aviso>\n" if self.aviso else ""
        return f"{warning}<resultado_sql filas={len(self.filas)}>\n{body}\n</resultado_sql>"


# ---------------------------------------------------------------- capa 1: validación


def validate_select(sql: str, max_rows: int) -> str:
    """Devuelve la consulta lista para ejecutar (con LIMIT) o lanza SqlRejected."""
    text = sql.strip()
    if not text:
        raise SqlRejected("La consulta está vacía.")
    try:
        statements = [s for s in sqlglot.parse(text, read="sqlite") if s is not None]
    except SqlglotError as exc:
        raise SqlRejected(f"No se pudo interpretar el SQL: {str(exc)[:200]}") from exc
    if len(statements) != 1:
        raise SqlRejected("Manda exactamente una sentencia SQL (sin ';' para encadenar otras).")
    tree = statements[0]
    if not isinstance(tree, ALLOWED_ROOTS):
        raise SqlRejected("Solo se permiten consultas SELECT (o WITH ... SELECT).")

    for node in tree.walk():
        if isinstance(node, FORBIDDEN_NODES):
            raise SqlRejected(
                f"La consulta contiene una operación no permitida ({node.key.upper()}): "
                "el historial es de solo lectura."
            )
        # sqlglot deja como Anonymous las funciones que no conoce: justo las propias de
        # SQLite como load_extension o writefile. Las conocidas también pasan por la lista
        # blanca del authorizer (capa 2) al ejecutarse.
        if isinstance(node, exp.Anonymous) and node.name.lower() not in ALLOWED_FUNCTIONS:
            raise SqlRejected(f"La función {node.name}() no está permitida.")
        if isinstance(node, exp.Table) and node.name.lower().startswith("sqlite_"):
            raise SqlRejected("No se pueden consultar las tablas internas de SQLite.")

    current = tree.args.get("limit")
    value = current.expression if isinstance(current, exp.Limit) else None
    if not (isinstance(value, exp.Literal) and value.is_int and int(value.this) <= max_rows):
        tree = tree.limit(max_rows, copy=False)
    return tree.sql(dialect="sqlite")


# ---------------------------------------------------------------- capa 2: authorizer


def authorizer(action: int, arg1: str | None, arg2: str | None, _db, _trigger) -> int:
    """Lista blanca de acciones de SQLite. Todo lo que no esté aquí se niega."""
    if action in (sqlite3.SQLITE_SELECT, sqlite3.SQLITE_RECURSIVE):
        return sqlite3.SQLITE_OK
    if action == sqlite3.SQLITE_READ and arg1 and not arg1.lower().startswith("sqlite_"):
        return sqlite3.SQLITE_OK
    if action == sqlite3.SQLITE_FUNCTION and arg2 and arg2.lower() in ALLOWED_FUNCTIONS:
        return sqlite3.SQLITE_OK
    return sqlite3.SQLITE_DENY


DEFAULT_MAX_BYTES = 1_000_000
# Otros límites de SQLite más bajos que su default (que es enorme). Una consulta legítima del
# agente queda muy por debajo de todos.
STATIC_LIMITS = {
    sqlite3.SQLITE_LIMIT_SQL_LENGTH: 20_000,  # bytes del texto SQL (Pydantic ya corta en 4,000)
    sqlite3.SQLITE_LIMIT_COMPOUND_SELECT: 50,  # SELECT unidos con UNION/EXCEPT/INTERSECT
    sqlite3.SQLITE_LIMIT_EXPR_DEPTH: 200,  # anidación de expresiones (consume pila)
    sqlite3.SQLITE_LIMIT_ATTACHED: 0,  # ATTACH ya lo niegan las capas 1 y 2; defensa extra
}


def open_guarded(
    path: Path, timeout_s: float, max_bytes: int = DEFAULT_MAX_BYTES
) -> sqlite3.Connection:
    """Conexión de solo lectura (capa 3) con authorizer (capa 2), tiempo máximo y límites de
    tamaño."""
    conn = open_readonly(path)
    conn.setlimit(sqlite3.SQLITE_LIMIT_LENGTH, max_bytes)
    for limit, value in STATIC_LIMITS.items():
        conn.setlimit(limit, value)
    deadline = time.monotonic() + timeout_s

    def check_time() -> int:
        # Un valor distinto de 0 interrumpe la consulta ("interrupted").
        return 1 if time.monotonic() > deadline else 0

    conn.set_progress_handler(check_time, 10_000)  # cada 10,000 instrucciones de SQLite
    conn.set_authorizer(authorizer)
    return conn


# ---------------------------------------------------------------- ejecución


def _cell(value: Any, max_chars: int = 300) -> Any:
    if isinstance(value, bytes):
        return f"<BLOB de {len(value)} bytes>"
    if isinstance(value, str) and len(value) > max_chars:
        return value[:max_chars] + "…"
    return value


def run_select(
    path: Path,
    sql: str,
    *,
    max_rows: int,
    timeout_s: float,
    max_chars: int,
    max_bytes: int = DEFAULT_MAX_BYTES,
) -> QueryResult:
    """Valida y ejecuta. Lanza SqlRejected (capa 1) o sqlite3.Error (capas 2 y 3, sintaxis,
    tiempo agotado). Ambos se devuelven al modelo como error para que corrija."""
    final_sql = validate_select(sql, max_rows)  # la que se reporta
    # Se ejecuta con una fila más del máximo para saber si el resultado se recortó.
    probe_sql = validate_select(sql, max_rows + 1)
    conn = open_guarded(path, timeout_s, max_bytes)
    try:
        try:
            cursor = conn.execute(probe_sql)
            columns = [d[0] for d in cursor.description or []]
            raw = cursor.fetchmany(max_rows + 1)
        except sqlite3.OperationalError as exc:
            if "interrupted" in str(exc):
                raise sqlite3.OperationalError(
                    f"La consulta pasó de {timeout_s:g} s y se canceló; simplifícala o filtra más."
                ) from exc
            raise
        except sqlite3.DataError as exc:  # "string or blob too big"
            raise sqlite3.DataError(
                f"Un valor de la consulta pasó de {max_bytes:,} bytes y se canceló; no armes "
                "cadenas enormes (printf, replace, group_concat)."
            ) from exc
    finally:
        conn.close()

    truncated = len(raw) > max_rows
    rows: list[list[Any]] = []
    size = 0
    for row in raw[:max_rows]:
        cells = [_cell(v) for v in row]
        size += len(json.dumps(cells, ensure_ascii=False, default=str))
        if size > max_chars:
            truncated = True
            break
        rows.append(cells)
    warning = (
        f"Resultado INCOMPLETO: recortado a {len(rows)} filas; hay más que no se muestran. No "
        "cuentes ni sumes estas filas: para totales haz otra consulta con COUNT/SUM/GROUP BY."
        if truncated
        else None
    )
    return QueryResult(final_sql, columns, rows, truncated, warning)
