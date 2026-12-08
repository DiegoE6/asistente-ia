"""buscar_manual: la búsqueda híbrida de la fase 3 como herramienta.

Los fragmentos regresan como bloques `search_result` dentro del tool_result: así las citas
nativas de la API funcionan igual que en /v1/manuales/preguntar.
"""

import re
import sqlite3
from contextlib import closing
from dataclasses import dataclass
from pathlib import Path

from fastapi import HTTPException
from pydantic import BaseModel, Field

from app.agent.tools.base import Tool, ToolContext, ToolOutcome
from app.rag.answer import search_block
from app.rag.search import SearchRequest, search
from app.sources.readonly import open_readonly


class SearchManualInput(BaseModel):
    consulta: str = Field(
        min_length=1,
        max_length=500,
        description="Consulta corta en inglés (los manuales están en inglés): el código de "
        "alarma o de parte y el síntoma o la tarea concreta, sin mezclar palabras en español y "
        "sin palabras genéricas como 'troubleshooting', 'first checks' o 'cause and corrective "
        "action'. Ejemplo: 'E-150 high discharge temperature'.",
    )
    equipo_modelo: str | None = Field(
        default=None,
        description="Modelo o código del equipo para filtrar (p. ej. HX-90 o EX-03). Pásalo "
        "siempre que la pregunta nombre un equipo: un código de planta se traduce solo a su "
        "modelo. Omítelo si la pregunta no nombra ninguno.",
    )


def equipment_model(path: Path, code: str) -> str | None:
    """El modelo del equipo según la base activa (solo lectura), o None si no se puede saber.

    Con el modelo, el agente del manual filtra la búsqueda a SU manual en vez de buscar en
    todos. Si la base no tiene tabla `equipos` (bases subidas), simplemente no hay pista.
    """
    try:
        with closing(open_readonly(path)) as conn:
            row = conn.execute(
                "select modelo from equipos where upper(codigo) = upper(?) limit 1", (code,)
            ).fetchone()
    except sqlite3.Error:
        return None
    return str(row[0]) if row and row[0] else None


ALARM_CODE = re.compile(r"\b[A-Z]-\d{3}\b", re.IGNORECASE)


def alarm_model(path: Path, query: str) -> tuple[str, list[str]] | None:
    """Fase 13: el modelo al que pertenecen los códigos de alarma de la consulta, según
    `catalogo_alarmas` de la base activa (solo lectura). None si no hay códigos, si son de
    varios modelos o si la base no tiene ese catálogo (bases subidas).

    Por qué: sin filtro, la búsqueda híbrida pone primero las tablas de alarmas de TODOS los
    manuales y la sección de la alarma se cae del top 5 (regresión de la fase 8, ver
    docs/fase-13-portafolio.md).
    """
    codes = sorted({c.upper() for c in ALARM_CODE.findall(query)})
    if not codes:
        return None
    marks = ",".join("?" * len(codes))
    try:
        with closing(open_readonly(path)) as conn:
            rows = conn.execute(
                f"select distinct modelo from catalogo_alarmas where upper(codigo) in ({marks})",
                codes,
            ).fetchall()
    except sqlite3.Error:
        return None
    models = {str(r[0]) for r in rows if r[0]}
    return (models.pop(), codes) if len(models) == 1 else None


@dataclass
class ManualFilter:
    model: str | None
    note: str | None = None  # se muestra cuando el filtro lo puso el código, no el agente


def resolve_filter(path: Path, query: str, equipo_modelo: str | None) -> ManualFilter:
    """El filtro de modelo de una búsqueda. Un `equipo_modelo` explícito manda (fase 8: un
    código de planta como IN-01 se traduce a su modelo); si no viene, se intenta con los
    códigos de alarma de la consulta."""
    if equipo_modelo:
        return ManualFilter(equipment_model(path, equipo_modelo) or equipo_modelo)
    found = alarm_model(path, query)
    if found is None:
        return ManualFilter(None)
    model, codes = found
    return ManualFilter(model, f"filtrado por {model} por la alarma {', '.join(codes)}")


def search_with_filter(
    context: ToolContext, embedder, query: str, chosen: ManualFilter
) -> tuple[list, str | None]:
    """Busca con el filtro; si el filtro automático deja 0 resultados (modelo sin manual
    cargado), repite sin filtro en vez de responder vacío."""
    found = search(
        context.settings,
        context.fragments,
        embedder,
        context.load_reranker,
        SearchRequest(consulta=query, equipo_modelo=chosen.model),
    )
    results = found.resultados if found.relevante else []
    if results or chosen.note is None:
        return results, chosen.note
    found = search(
        context.settings,
        context.fragments,
        embedder,
        context.load_reranker,
        SearchRequest(consulta=query),
    )
    note = f"sin manual de {chosen.model}: búsqueda en todos los manuales"
    return (found.resultados if found.relevante else []), note


def run(params: SearchManualInput, context: ToolContext) -> ToolOutcome:
    chosen = resolve_filter(context.source_path, params.consulta, params.equipo_modelo)
    try:
        embedder = context.load_embedder()
    except HTTPException as exc:
        return ToolOutcome.error(str(exc.detail))
    results, note = search_with_filter(context, embedder, params.consulta, chosen)
    prefix = f"({note[0].upper()}{note[1:]}.) " if note else ""
    if not results:
        return ToolOutcome(
            content=f"{prefix}No hay fragmentos relevantes en los manuales para esa consulta.",
            summary=f"{prefix}0 fragmentos relevantes",
        )
    for fragment in results:
        context.state.fragments[str(fragment.fragmento_id)] = fragment
    pages = ", ".join(f"{f.equipo_modelo or f.manual} p. {f.pagina}" for f in results)
    # La API exige que, si un tool_result trae bloques search_result, TODOS lo sean: la nota
    # del filtro no puede ir como texto aquí. La ve la persona (resumen y evento); al modelo
    # le basta el título de cada fragmento, que ya dice el modelo y la página.
    events = [("filtro_manual", {"nota": note})] if note else []
    return ToolOutcome(
        content=[search_block(f) for f in results],
        summary=f"{prefix}{len(results)} fragmentos: {pages}",
        events=events,
    )


TOOL = Tool(
    name="buscar_manual",
    description=(
        "Busca en los manuales de los equipos (especificaciones, seguridad y LOTO, operación, "
        "plan de mantenimiento, códigos de alarma, troubleshooting, refacciones). Úsala para "
        "qué revisar, cómo hacer un procedimiento o qué dice el fabricante. Devuelve fragmentos "
        "que debes citar."
    ),
    input_model=SearchManualInput,
    run=run,
)
