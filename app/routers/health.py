import psycopg
from fastapi import APIRouter
from pydantic import BaseModel

from app.config import get_settings
from app.db import check_database, connect
from app.rag.repository import FragmentRepository

router = APIRouter(tags=["health"])


class HealthResponse(BaseModel):
    status: str
    app: str
    database: str
    ia: str
    indice: str  # "al día", "N manuales sin indexar" o "sin conexión"


def index_status() -> str:
    """Cuántos manuales faltan por indexar con el modelo de embeddings actual (solo lectura)."""
    try:
        with connect() as conn:
            pending = FragmentRepository(conn).manuals_to_index(get_settings().embeddings_modelo)
    except psycopg.Error:
        return "sin conexión"
    if not pending:
        return "al día"
    return f"{len(pending)} manual{'es' if len(pending) > 1 else ''} sin indexar"


@router.get("/health", response_model=HealthResponse)
def health() -> HealthResponse:
    """Indica si la API está viva y si alcanza a Postgres.

    Responde 200 aunque la base no conteste: la API sigue viva y el campo
    `database` dice qué está fallando. `ia` dice si hay clave de Anthropic (no llama a la
    API) e `indice`, si hay manuales sin indexar.
    """
    db_ok = check_database()
    settings = get_settings()
    return HealthResponse(
        status="ok" if db_ok else "degradado",
        app=settings.app_name,
        database="ok" if db_ok else "sin conexión",
        ia="configurada" if settings.ia_configurada else "sin clave",
        indice=index_status() if db_ok else "sin conexión",
    )
