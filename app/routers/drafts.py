"""Órdenes de trabajo en borrador: listar, confirmar y descartar (acción de una persona).

Confirmar o descartar solo cambia el estado en la tabla `ordenes_borrador` de la app. Nunca
se escribe en la base de historial de la planta.
"""

from uuid import UUID

from fastapi import APIRouter, HTTPException, Query, status
from pydantic import BaseModel, Field

from app.agent.drafts import DraftOrder, Estado
from app.dependencies import DraftRepoDep

router = APIRouter(prefix="/v1/ordenes-borrador", tags=["ordenes"])


class ResolveRequest(BaseModel):
    resuelto_por: str = Field(
        min_length=1, max_length=100, description="Quién confirma o descarta", examples=["Ana"]
    )


@router.get("", response_model=list[DraftOrder])
def list_drafts(
    repo: DraftRepoDep,
    estado: Estado | None = None,
    limite: int = Query(default=100, ge=1, le=500),
) -> list[DraftOrder]:
    """Borradores, del más nuevo al más viejo. Filtra con `estado=borrador` para ver pendientes."""
    return repo.list(estado, limite)


def _resolve(repo: DraftRepoDep, draft_id: UUID, estado: Estado, by: str) -> DraftOrder:
    draft = repo.resolve(draft_id, estado, by)
    if draft is not None:
        return draft
    if repo.get(draft_id) is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "No existe ese borrador.")
    raise HTTPException(status.HTTP_409_CONFLICT, "Ese borrador ya se confirmó o se descartó.")


@router.post("/{draft_id}/confirmar", response_model=DraftOrder)
def confirm_draft(draft_id: UUID, body: ResolveRequest, repo: DraftRepoDep) -> DraftOrder:
    return _resolve(repo, draft_id, "confirmada", body.resuelto_por)


@router.post("/{draft_id}/descartar", response_model=DraftOrder)
def discard_draft(draft_id: UUID, body: ResolveRequest, repo: DraftRepoDep) -> DraftOrder:
    return _resolve(repo, draft_id, "descartada", body.resuelto_por)
