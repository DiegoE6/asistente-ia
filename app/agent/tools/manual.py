"""buscar_manual: la búsqueda híbrida de la fase 3 como herramienta.

Los fragmentos regresan como bloques `search_result` dentro del tool_result: así las citas
nativas de la API funcionan igual que en /v1/manuales/preguntar.
"""

from fastapi import HTTPException
from pydantic import BaseModel, Field

from app.agent.tools.base import Tool, ToolContext, ToolOutcome
from app.rag.answer import search_block
from app.rag.search import SearchRequest, search


class SearchManualInput(BaseModel):
    consulta: str = Field(
        min_length=1,
        max_length=500,
        description="Qué buscar en los manuales; puede ir en español (los manuales están en "
        "inglés y la búsqueda es multilingüe). Incluye códigos de alarma o de parte si los hay.",
    )
    equipo_modelo: str | None = Field(
        default=None,
        description="Modelo del equipo para filtrar (p. ej. HX-90), como aparece en la columna "
        "`modelo` de la tabla de equipos. Omítelo si no lo sabes.",
    )


def run(params: SearchManualInput, context: ToolContext) -> ToolOutcome:
    try:
        embedder = context.load_embedder()
    except HTTPException as exc:
        return ToolOutcome.error(str(exc.detail))
    found = search(
        context.settings,
        context.fragments,
        embedder,
        context.load_reranker,
        SearchRequest(consulta=params.consulta, equipo_modelo=params.equipo_modelo),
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
