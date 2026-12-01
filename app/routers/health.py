from fastapi import APIRouter
from pydantic import BaseModel

from app.config import get_settings
from app.db import check_database

router = APIRouter(tags=["health"])


class HealthResponse(BaseModel):
    status: str
    app: str
    database: str


@router.get("/health", response_model=HealthResponse)
def health() -> HealthResponse:
    """Indica si la API está viva y si alcanza a Postgres.

    Responde 200 aunque la base no conteste: la API sigue viva y el campo
    `database` dice qué está fallando.
    """
    db_ok = check_database()
    return HealthResponse(
        status="ok" if db_ok else "degradado",
        app=get_settings().app_name,
        database="ok" if db_ok else "sin conexión",
    )
