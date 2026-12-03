from fastapi import APIRouter
from pydantic import BaseModel

from app.config import get_settings
from app.db import check_database

router = APIRouter(tags=["health"])


class HealthResponse(BaseModel):
    status: str
    app: str
    database: str
    ia: str


@router.get("/health", response_model=HealthResponse)
def health() -> HealthResponse:
    """Indica si la API está viva y si alcanza a Postgres.

    Responde 200 aunque la base no conteste: la API sigue viva y el campo
    `database` dice qué está fallando. `ia` dice si hay clave de Anthropic (no llama a la API).
    """
    db_ok = check_database()
    settings = get_settings()
    return HealthResponse(
        status="ok" if db_ok else "degradado",
        app=settings.app_name,
        database="ok" if db_ok else "sin conexión",
        ia="configurada" if settings.ia_configurada else "sin clave",
    )
