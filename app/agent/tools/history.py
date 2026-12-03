"""describir_historial y consultar_historial: el historial de la planta, en solo lectura."""

import json
import sqlite3

from pydantic import BaseModel, Field

from app.agent.sql_guard import SqlRejected, run_select
from app.agent.tools.base import Tool, ToolContext, ToolOutcome
from app.sources.readonly import read_schema

SAMPLE_ROWS = 2
SAMPLE_CELL_CHARS = 80
SCHEMA_MAX_CHARS = 8000
EVENT_SAMPLE_ROWS = 20  # filas que ve la tabla de la interfaz en el evento `sql`


def _cell(value: object) -> object:
    if value is None or isinstance(value, (bool, int, float)):
        return value
    if isinstance(value, bytes):
        return f"<binario de {len(value)} bytes>"
    return _short(str(value))


def sample_rows(rows: list[list[object]]) -> list[list[object]]:
    """Las primeras filas para la interfaz: textos largos recortados y todo convertible a JSON."""
    return [[_cell(v) for v in row] for row in rows[:EVENT_SAMPLE_ROWS]]


class DescribeInput(BaseModel):
    pass


def _short(value: object) -> object:
    if isinstance(value, str) and len(value) > SAMPLE_CELL_CHARS:
        return value[:SAMPLE_CELL_CHARS] + "…"
    return value


def describe(_params: DescribeInput, context: ToolContext) -> ToolOutcome:
    tables = read_schema(context.source_path, sample_rows=SAMPLE_ROWS)
    lines = [f"Base activa: {context.source.nombre} (SQLite)."]
    for table in tables:
        columns = ", ".join(f"{c.nombre} {c.tipo or '?'}" for c in table.columnas)
        lines.append(f"\nTabla {table.nombre} ({table.num_filas} filas): {columns}")
        for row in table.muestra:
            sample = {k: _short(v) for k, v in row.items()}
            lines.append(f"  ejemplo: {json.dumps(sample, ensure_ascii=False, default=str)}")
    text = "\n".join(lines)
    if len(text) > SCHEMA_MAX_CHARS:
        text = text[:SCHEMA_MAX_CHARS] + "\n<aviso>Esquema recortado.</aviso>"
    return ToolOutcome(
        content=f"<esquema>\n{text}\n</esquema>",
        summary=f"{len(tables)} tablas: {', '.join(t.nombre for t in tables)}",
    )


class QueryInput(BaseModel):
    sql: str = Field(
        min_length=1,
        max_length=4000,
        description="UNA sola consulta SELECT de SQLite (se permite WITH ... SELECT). Sin ';'. "
        "Prefiere COUNT/SUM/GROUP BY a traer muchas filas. Se agrega LIMIT si no lo trae.",
    )
    proposito: str = Field(
        min_length=1, max_length=300, description="Para qué es la consulta, en una frase."
    )


def query(params: QueryInput, context: ToolContext) -> ToolOutcome:
    settings = context.settings
    if context.state.sql_failures >= settings.sql_max_intentos_fallidos:
        return ToolOutcome.error(
            "Se alcanzó el límite de consultas fallidas en esta pregunta. No vuelvas a "
            "consultar: responde con lo que ya tienes y di qué no pudiste averiguar."
        )
    try:
        result = run_select(
            context.source_path,
            params.sql,
            max_rows=settings.sql_max_filas,
            timeout_s=settings.sql_tiempo_max_s,
            max_chars=settings.sql_max_resultado_caracteres,
            max_bytes=settings.sql_max_bytes,
        )
    except (SqlRejected, sqlite3.Error) as exc:
        context.state.sql_failures += 1
        remaining = settings.sql_max_intentos_fallidos - context.state.sql_failures
        outcome = ToolOutcome.error(
            f"La consulta falló: {exc}. Te quedan {remaining} intentos; revisa el esquema con "
            "describir_historial si no estás seguro de los nombres."
        )
        outcome.events.append(
            ("sql", {"consulta": params.sql, "proposito": params.proposito, "error": str(exc)})
        )
        return outcome
    return ToolOutcome(
        content=result.to_model_text(),
        summary=f"{len(result.filas)} filas" + (" (recortado)" if result.truncado else ""),
        events=[
            (
                "sql",
                {
                    "consulta": result.sql,
                    "proposito": params.proposito,
                    "filas": len(result.filas),
                    "truncado": result.truncado,
                    # Para la tabla de la interfaz (va al navegador, no al modelo).
                    "columnas": result.columnas,
                    "muestra": sample_rows(result.filas),
                },
            )
        ],
    )


DESCRIBE_TOOL = Tool(
    name="describir_historial",
    description=(
        "Devuelve el esquema de la base de historial de la planta (tablas, columnas con tipo y "
        "2 filas de ejemplo). Úsala antes de consultar_historial si no conoces las tablas."
    ),
    input_model=DescribeInput,
    run=describe,
)

QUERY_TOOL = Tool(
    name="consultar_historial",
    description=(
        "Ejecuta una consulta SELECT de solo lectura (SQLite) sobre el historial de la planta: "
        "órdenes de trabajo, fallas, alarmas, refacciones, técnicos. Úsala para cuántas veces, "
        "cuándo, cuánto tiempo, qué se cambió. En la planta de ejemplo las fechas son texto ISO "
        "('2026-03-14 10:32:05')."
    ),
    input_model=QueryInput,
    run=query,
)
