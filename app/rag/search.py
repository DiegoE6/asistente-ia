"""Búsqueda en los manuales: vector, texto o híbrida (RRF), con reranking opcional.

RRF (Reciprocal Rank Fusion): cada fragmento suma 1 / (60 + posición) por cada lista en la que
aparece. Así gana lo que sale arriba en las dos búsquedas, sin comparar puntajes de escalas
distintas (similitud coseno contra ts_rank), que no se pueden sumar directamente.
"""

from collections.abc import Callable
from typing import Literal, Protocol
from uuid import UUID

from pydantic import BaseModel, Field

from app.config import Settings
from app.rag.embeddings import Embedder, Reranker, sigmoid
from app.rag.repository import Filters, Hit, text_query_terms

RRF_K = 60  # valor estándar del artículo original; suaviza la ventaja del primer lugar

Mode = Literal["vector", "texto", "hibrido"]


class FragmentSearch(Protocol):
    def search_vector(self, embedding: list[float], limit: int, filters: Filters) -> list[Hit]: ...

    def search_text(self, terms: list[str], limit: int, filters: Filters) -> list[Hit]: ...


class SearchRequest(BaseModel):
    consulta: str = Field(min_length=1, examples=["¿qué reviso primero con la alarma E-214?"])
    top_k: int | None = Field(default=None, ge=1, le=20, description="Default: RAG_TOP_K")
    modo: Mode | None = Field(default=None, description="Default: RAG_MODO")
    rerank: bool | None = Field(default=None, description="Default: RAG_RERANK")
    manual_id: UUID | None = None
    equipo_modelo: str | None = Field(default=None, examples=[None])


class Scores(BaseModel):
    vector: float | None = None  # similitud coseno (0 a 1)
    texto: float | None = None  # ts_rank
    rrf: float | None = None
    rerank: float | None = None  # sigmoide del logit del reranker (0 a 1)


class Fragment(BaseModel):
    fragmento_id: UUID
    manual_id: UUID
    manual: str
    equipo_modelo: str | None
    pagina: int
    seccion: str | None
    texto: str
    puntajes: Scores


class SearchResult(BaseModel):
    consulta: str
    modo: Mode
    rerank: bool
    relevante: bool  # el mejor fragmento pasa el umbral (si no, `preguntar` no llama a Claude)
    resultados: list[Fragment]


def rrf(rankings: list[list[UUID]], k: int = RRF_K) -> dict[UUID, float]:
    """Fusiona listas ordenadas (la mejor primero) en un puntaje por id."""
    scores: dict[UUID, float] = {}
    for ranking in rankings:
        for position, item in enumerate(ranking, start=1):
            scores[item] = scores.get(item, 0.0) + 1 / (k + position)
    return scores


def _to_fragment(hit: Hit, scores: Scores) -> Fragment:
    return Fragment(
        fragmento_id=hit.fragmento_id,
        manual_id=hit.manual_id,
        manual=hit.manual,
        equipo_modelo=hit.equipo_modelo,
        pagina=hit.numero_pagina,
        seccion=hit.seccion,
        texto=hit.texto,
        puntajes=scores,
    )


def _is_relevant(settings: Settings, fragments: list[Fragment], reranked: bool) -> bool:
    """El umbral se compara con el reranker (0 a 1) o, sin él, con la similitud coseno."""
    if not fragments:
        return False
    if reranked:
        return (fragments[0].puntajes.rerank or 0.0) >= settings.rag_umbral
    similarities = [f.puntajes.vector for f in fragments if f.puntajes.vector is not None]
    if similarities:
        return max(similarities) >= settings.rag_umbral_vector
    return True  # solo texto: que haya coincidencias ya es la señal


def search(
    settings: Settings,
    repo: FragmentSearch,
    embedder: Embedder,
    load_reranker: Callable[[], Reranker],
    request: SearchRequest,
) -> SearchResult:
    mode: Mode = request.modo or settings.rag_modo
    use_rerank = settings.rag_rerank if request.rerank is None else request.rerank
    top_k = request.top_k or settings.rag_top_k
    pool = max(settings.rag_candidatos, top_k)
    filters = Filters(manual_id=request.manual_id, equipo_modelo=request.equipo_modelo)

    vector_hits = (
        repo.search_vector(embedder.embed_query(request.consulta), pool, filters)
        if mode in ("vector", "hibrido")
        else []
    )
    text_hits = (
        repo.search_text(text_query_terms(request.consulta), pool, filters)
        if mode in ("texto", "hibrido")
        else []
    )

    hits: dict[UUID, Hit] = {}
    scores: dict[UUID, Scores] = {}
    for hit in vector_hits:
        hits[hit.fragmento_id] = hit
        scores[hit.fragmento_id] = Scores(vector=round(hit.puntaje, 4))
    for hit in text_hits:
        hits.setdefault(hit.fragmento_id, hit)
        scores.setdefault(hit.fragmento_id, Scores()).texto = round(hit.puntaje, 4)

    if mode == "hibrido":
        fused = rrf([[h.fragmento_id for h in vector_hits], [h.fragmento_id for h in text_hits]])
        for item, value in fused.items():
            scores[item].rrf = round(value, 5)
        order = sorted(fused, key=fused.get, reverse=True)
    else:
        order = [h.fragmento_id for h in (vector_hits or text_hits)]
    candidates = [_to_fragment(hits[item], scores[item]) for item in order[:pool]]

    if use_rerank and candidates:
        logits = load_reranker().score(
            request.consulta, [f"{c.seccion or ''}\n{c.texto}" for c in candidates]
        )
        for candidate, logit in zip(candidates, logits, strict=True):
            candidate.puntajes.rerank = round(sigmoid(logit), 4)
        candidates.sort(key=lambda c: c.puntajes.rerank or 0.0, reverse=True)

    results = candidates[:top_k]
    return SearchResult(
        consulta=request.consulta,
        modo=mode,
        rerank=use_rerank,
        relevante=_is_relevant(settings, results, use_rerank),
        resultados=results,
    )
