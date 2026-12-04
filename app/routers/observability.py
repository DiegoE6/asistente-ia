"""Feedback 👍/👎 de las respuestas y métricas de uso (página Métricas)."""

from typing import Annotated, Literal
from uuid import UUID

import psycopg
from fastapi import APIRouter, Depends, Query
from pydantic import BaseModel, Field

from app.db import get_db
from app.observability.metrics import Feedback, Metrics, ObservabilityRepository

router = APIRouter(prefix="/v1", tags=["observabilidad"])


def get_observability_repository(
    conn: Annotated[psycopg.Connection, Depends(get_db)],
) -> ObservabilityRepository:
    return ObservabilityRepository(conn)


ObservabilityRepoDep = Annotated[ObservabilityRepository, Depends(get_observability_repository)]


class FeedbackRequest(BaseModel):
    trace_id: str = Field(
        pattern=r"^[0-9a-f]{32}$",
        description="El trace id de la respuesta (header X-Trace-Id o evento `uso`)",
    )
    valor: Literal[1, -1] = Field(description="1 = 👍, -1 = 👎")
    conversacion_id: UUID | None = None
    comentario: str | None = Field(default=None, max_length=500)


@router.post("/feedback", response_model=Feedback)
def save_feedback(body: FeedbackRequest, repo: ObservabilityRepoDep) -> Feedback:
    """Guarda el voto de una respuesta. Un voto por respuesta: si se vuelve a votar, se
    reemplaza (también el comentario)."""
    comentario = body.comentario.strip() if body.comentario else None
    return repo.save_feedback(body.trace_id, body.conversacion_id, body.valor, comentario or None)


@router.get("/metricas", response_model=Metrics)
def get_metrics(repo: ObservabilityRepoDep, dias: int = Query(default=7, ge=1, le=90)) -> Metrics:
    """Métricas de los últimos `dias` (solo lectura): preguntas, costo, latencia p50/p95,
    caché, por modelo y por endpoint, las preguntas con más iteraciones y el feedback."""
    return repo.metrics(dias)
