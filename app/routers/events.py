"""Eventos de alarma recibidos y entregas del webhook saliente (página Eventos)."""

from datetime import UTC, datetime
from typing import Annotated
from uuid import UUID

from fastapi import APIRouter, HTTPException, Query, status

from app.dependencies import DeliveryRepoDep, EventRepoDep
from app.integrations.deliveries import Delivery, DeliveryAttempt, EstadoEntrega
from app.integrations.events import EstadoEvento, StoredEvent
from app.integrations.worker import worker

router = APIRouter(prefix="/v1", tags=["integraciones"])

Limite = Annotated[int, Query(ge=1, le=500)]


@router.get("/eventos", response_model=list[StoredEvent])
def list_events(
    repo: EventRepoDep, estado: EstadoEvento | None = None, limite: Limite = 100
) -> list[StoredEvent]:
    """Eventos de alarma, del más nuevo al más viejo, con su estado y el borrador ligado."""
    return repo.list(estado, limite)


@router.get("/eventos/{event_id}", response_model=StoredEvent)
def get_event(event_id: UUID, repo: EventRepoDep) -> StoredEvent:
    event = repo.get(event_id)
    if event is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "No existe ese evento.")
    return event


@router.get("/entregas", response_model=list[Delivery])
def list_deliveries(
    repo: DeliveryRepoDep, estado: EstadoEntrega | None = None, limite: Limite = 100
) -> list[Delivery]:
    """Notificaciones del webhook saliente con su último intento, código y error."""
    return repo.list(estado, limite)


@router.get("/entregas/{delivery_id}/intentos", response_model=list[DeliveryAttempt])
def list_attempts(delivery_id: UUID, repo: DeliveryRepoDep) -> list[DeliveryAttempt]:
    if repo.get(delivery_id) is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "No existe esa entrega.")
    return repo.attempts(delivery_id)


@router.post("/entregas/{delivery_id}/reintentar", response_model=Delivery)
def retry_delivery(delivery_id: UUID, repo: DeliveryRepoDep) -> Delivery:
    """Vuelve a mandar una entrega `fallida` (dead letter), con intentos nuevos."""
    delivery = repo.retry(delivery_id, datetime.now(UTC))
    if delivery is not None:
        worker.wake()
        return delivery
    if repo.get(delivery_id) is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "No existe esa entrega.")
    raise HTTPException(status.HTTP_409_CONFLICT, "Solo se reintentan las entregas fallidas.")
