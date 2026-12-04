"""buscar_manual: la búsqueda híbrida de la fase 3 como herramienta.

Los fragmentos regresan como bloques `search_result` dentro del tool_result: así las citas
nativas de la API funcionan igual que en /v1/manuales/preguntar.
"""

import sqlite3
from contextlib import closing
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
        description="Qué buscar en los manuales, escrito en inglés (los manuales están en "
        "inglés): traduce la pregunta completa, sin mezclar palabras en español. Incluye códigos "
        "de alarma o de parte si los hay.",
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


def run(params: SearchManualInput, context: ToolContext) -> ToolOutcome:
    # Fase 8: si llega un código de planta (IN-01) en vez del modelo (HM-250), se traduce;
    # antes filtraba por un modelo que no existe y la búsqueda regresaba 0 fragmentos.
    model = params.equipo_modelo
    if model:
        model = equipment_model(context.source_path, model) or model
    try:
        embedder = context.load_embedder()
    except HTTPException as exc:
        return ToolOutcome.error(str(exc.detail))
    found = search(
        context.settings,
        context.fragments,
        embedder,
        context.load_reranker,
        SearchRequest(consulta=params.consulta, equipo_modelo=model),
    )
    if not found.relevante or not found.resultados:
        return ToolOutcome(
            content="No hay fragmentos relevantes en los manuales para esa consulta.",
            summary="0 fragmentos relevantes",
        )
    for fragment in found.resultados:
        context.state.fragments[str(fragment.fragmento_id)] = fragment
    pages = ", ".join(f"{f.equipo_modelo or f.manual} p. {f.pagina}" for f in found.resultados)
    return ToolOutcome(
        content=[search_block(f) for f in found.resultados],
        summary=f"{len(found.resultados)} fragmentos: {pages}",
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
