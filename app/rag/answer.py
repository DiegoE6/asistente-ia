"""Responder una pregunta con los manuales, citando manual y página.

Se usan las *citations* de la API: cada fragmento va como un bloque `search_result` (con
`source` = id del fragmento) y Claude devuelve citas que apuntan a esos bloques, con el texto
citado literal. Además se valida del lado de la app: una cita que no corresponda a un
fragmento enviado se descarta. Si no queda ninguna cita válida, la respuesta se reemplaza por
"No lo encontré en los manuales" (cada respuesta debe mostrar su fuente).
"""

import logging
from collections.abc import Callable
from uuid import UUID

import anthropic
from fastapi import HTTPException, status
from pydantic import BaseModel, Field

from app.config import Settings
from app.llm.cache import cached_system
from app.llm.client import resolve_model
from app.llm.costs import Uso
from app.llm.errors import REFUSAL, translate
from app.llm.prompts import RAG_PROMPT, load_prompt
from app.observability.llm import llm_call
from app.rag.embeddings import Embedder, Reranker
from app.rag.search import Fragment, FragmentSearch, SearchRequest, search

logger = logging.getLogger(__name__)

NOT_FOUND = "No lo encontré en los manuales."


class AskRequest(BaseModel):
    pregunta: str = Field(min_length=1, examples=["¿qué reviso primero con la alarma E-214?"])
    manual_id: UUID | None = None
    equipo_modelo: str | None = Field(default=None, examples=[None])
    modelo: str | None = Field(default=None, description="Si no se manda, ANTHROPIC_MODEL")


class Cita(BaseModel):
    numero: int  # el [n] que aparece en la respuesta
    manual: str
    manual_id: UUID
    pagina: int
    seccion: str | None
    fragmento_id: UUID
    texto_citado: str


class AskResponse(BaseModel):
    respuesta: str
    encontrado: bool
    citas: list[Cita]
    prompt_version: str
    uso: Uso


def _no_usage(model: str) -> Uso:
    return Uso(modelo=model, tokens_entrada=0, tokens_salida=0, costo_usd=0.0)


def search_block(fragment: Fragment) -> dict:
    """Un fragmento como bloque `search_result`: así va delimitado y separado de la pregunta."""
    label = fragment.equipo_modelo or fragment.manual
    title = f"{label} · pág. {fragment.pagina}"
    if fragment.seccion:
        title += f" · {fragment.seccion}"
    return {
        "type": "search_result",
        "source": str(fragment.fragmento_id),
        "title": title,
        "content": [{"type": "text", "text": fragment.texto}],
        "citations": {"enabled": True},
    }


def _build_answer(content: list, fragments: list[Fragment]) -> tuple[str, list[Cita]]:
    """Une el texto y numera las citas válidas: '... regrease the bearing [1].'"""
    by_index = dict(enumerate(fragments))
    citas: dict[UUID, Cita] = {}
    parts: list[str] = []
    for block in content:
        if block.type != "text":
            continue
        parts.append(block.text)
        numbers: list[int] = []
        for citation in block.citations or []:
            fragment = by_index.get(getattr(citation, "search_result_index", -1))
            if (
                citation.type != "search_result_location"
                or fragment is None
                or citation.source != str(fragment.fragmento_id)
            ):
                logger.warning("Cita descartada: no apunta a un fragmento enviado (%s)", citation)
                continue
            cita = citas.get(fragment.fragmento_id)
            if cita is None:
                cita = Cita(
                    numero=len(citas) + 1,
                    manual=fragment.manual,
                    manual_id=fragment.manual_id,
                    pagina=fragment.pagina,
                    seccion=fragment.seccion,
                    fragmento_id=fragment.fragmento_id,
                    texto_citado=citation.cited_text,
                )
                citas[fragment.fragmento_id] = cita
            if cita.numero not in numbers:
                numbers.append(cita.numero)
        if numbers:
            parts.append(" " + "".join(f"[{n}]" for n in numbers))
    return "".join(parts).strip(), list(citas.values())


def ask(
    client: anthropic.Anthropic,
    settings: Settings,
    repo: FragmentSearch,
    embedder: Embedder,
    load_reranker: Callable[[], Reranker],
    request: AskRequest,
) -> AskResponse:
    model = resolve_model(settings, request.modelo)
    question = request.pregunta.strip()
    if not question or len(question) > settings.rag_max_caracteres:
        raise HTTPException(
            status.HTTP_422_UNPROCESSABLE_CONTENT,
            f"La pregunta debe tener entre 1 y {settings.rag_max_caracteres} caracteres.",
        )
    prompt = load_prompt(RAG_PROMPT)
    found = search(
        settings,
        repo,
        embedder,
        load_reranker,
        SearchRequest(
            consulta=question, manual_id=request.manual_id, equipo_modelo=request.equipo_modelo
        ),
    )
    if not found.relevante:
        # Nada pasa el umbral: no se llama a Claude ($0).
        return AskResponse(
            respuesta=NOT_FOUND,
            encontrado=False,
            citas=[],
            prompt_version=prompt.version,
            uso=_no_usage(model),
        )

    content = [search_block(f) for f in found.resultados]
    content.append({"type": "text", "text": f"<pregunta>\n{question}\n</pregunta>"})
    try:
        with llm_call(settings, model, "preguntar", prompt_version=prompt.version) as call:
            response = client.messages.create(
                model=model,
                max_tokens=settings.rag_max_tokens,
                system=cached_system(settings, prompt.texto),
                messages=[{"role": "user", "content": content}],
                output_config={"effort": settings.anthropic_effort},
            )
            uso = call.finish(response.usage, response.stop_reason)
    except anthropic.AnthropicError as exc:
        raise translate(exc).to_http() from exc
    if response.stop_reason == "refusal":
        raise REFUSAL.to_http()

    text, citas = _build_answer(response.content, found.resultados)
    if not citas:
        # Se guarda en el log lo que dijo Claude: sirve para las evaluaciones (fase 6).
        logger.info("Respuesta sin citas reemplazada por '%s'. Original: %r", NOT_FOUND, text)
        text = NOT_FOUND
    return AskResponse(
        respuesta=text,
        encontrado=bool(citas),
        citas=citas,
        prompt_version=prompt.version,
        uso=uso,
    )
