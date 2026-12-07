"""Control de acceso de la API: API key con permisos y rate limiting, en un solo lugar.

Es una dependencia GLOBAL de la app (`FastAPI(dependencies=[...])`): corre antes de cada
endpoint. Decide el permiso por método y ruta:

| Ruta                                                          | Permiso    |
|---------------------------------------------------------------|------------|
| /health, /docs, /redoc, /openapi.json (y /mcp, con su token)   | público    |
| /v1/webhooks/*                                                | webhooks   |
| GET (y POST /v1/manuales/buscar: buscar no escribe ni cuesta) | lectura    |
| POST /v1/agente, /v2/agente, /v1/chat, /v1/manuales/preguntar, |            |
| /v1/reportes/estructurar, /v1/feedback                        | agente     |
| cualquier otra escritura (subir/borrar, OCR, reindexar,       |            |
| confirmar/descartar, reanudar v2, reintentar entregas)        | admin      |

Con REQUIERE_API_KEY=false (local) se deja pasar sin key; si se manda una, se valida igual.
Después se aplica el rate limit a los endpoints caros, por key o, sin key, por IP.
"""

import logging
from collections.abc import Callable
from contextlib import closing
from datetime import UTC, datetime
from typing import Annotated

from fastapi import Depends, HTTPException, Request, Security, status
from fastapi.security import APIKeyHeader

from app.config import Settings, get_settings
from app.integrations.api_keys import ApiKey, ApiKeyRepository, Permiso
from app.integrations.rate_limit import Limit, PostgresRateLimiter

logger = logging.getLogger(__name__)

API_KEY_HEADER = "X-API-Key"
api_key_header = APIKeyHeader(
    name=API_KEY_HEADER,
    auto_error=False,
    description="API key de integración (obligatoria si REQUIERE_API_KEY=true).",
)

PUBLIC_PREFIXES = ("/health", "/docs", "/redoc", "/openapi.json", "/mcp")
AGENT_POSTS = {
    "/v1/agente",
    "/v2/agente",
    "/v1/chat",
    "/v1/manuales/preguntar",
    "/v1/reportes/estructurar",
    "/v1/feedback",
}
READ_POSTS = {"/v1/manuales/buscar"}
READ_METHODS = {"GET", "HEAD", "OPTIONS"}


def required_permission(method: str, path: str) -> Permiso | None:
    """El permiso que pide la ruta, o None si es pública."""
    path = path.rstrip("/") or "/"
    if path == "/" or path.startswith(PUBLIC_PREFIXES):
        return None
    if path.startswith("/v1/webhooks/"):
        return "webhooks"
    if method in READ_METHODS or path in READ_POSTS:
        return "lectura"
    if path in AGENT_POSTS:
        return "agente"
    return "admin"


def rate_bucket(method: str, path: str, settings: Settings) -> tuple[str, Limit] | None:
    """El grupo de rate limit de la ruta (endpoints caros), o None si no tiene límite."""
    path = path.rstrip("/")
    if method != "POST":
        return None
    if path.startswith("/v1/webhooks/"):
        return "webhooks", Limit(settings.limite_webhooks_por_min, settings.limite_webhooks_rafaga)
    if path in {"/v1/agente", "/v2/agente", "/v1/chat"} or (
        path.startswith("/v2/agente/") and path.endswith("/reanudar")
    ):
        return "agente", Limit(settings.limite_agente_por_min, settings.limite_agente_rafaga)
    return None


# --------------------------------------------------------------- dependencias reemplazables

KeyLookup = Callable[[str], ApiKey | None]


def get_key_lookup(settings: Annotated[Settings, Depends(get_settings)]) -> KeyLookup:
    """Busca la key por su hash y anota el último uso. Abre la conexión solo si llega una key
    (sin key no se toca Postgres). En las pruebas se reemplaza por un dict."""

    def lookup(key: str) -> ApiKey | None:
        from app.db import connect

        with closing(connect(settings.database_url, autocommit=True)) as conn:
            repo = ApiKeyRepository(conn)
            found = repo.find(key)
            if found is not None and found.activa:
                repo.touch(found.id)
            return found

    return lookup


def get_rate_limiter(settings: Annotated[Settings, Depends(get_settings)]):
    return PostgresRateLimiter(settings.database_url)


def get_clock() -> Callable[[], datetime]:
    return lambda: datetime.now(UTC)


def client_ip(request: Request) -> str:
    return request.client.host if request.client else "desconocida"


def check_access(
    request: Request,
    settings: Annotated[Settings, Depends(get_settings)],
    key: Annotated[str | None, Security(api_key_header)],
    lookup: Annotated[KeyLookup, Depends(get_key_lookup)],
    limiter: Annotated[object, Depends(get_rate_limiter)],
    clock: Annotated[Callable[[], datetime], Depends(get_clock)],
) -> None:
    permiso = required_permission(request.method, request.url.path)
    if permiso is None:
        return
    if key:
        found = lookup(key)
        if found is None or not found.activa:
            raise HTTPException(
                status.HTTP_401_UNAUTHORIZED,
                "API key inválida o revocada.",
                headers={"WWW-Authenticate": "ApiKey"},
            )
        if permiso not in found.permisos:
            raise HTTPException(
                status.HTTP_403_FORBIDDEN, f"La API key no tiene el permiso `{permiso}`."
            )
        client = f"key:{found.id}"
    elif settings.requiere_api_key:
        raise HTTPException(
            status.HTTP_401_UNAUTHORIZED,
            f"Falta el header {API_KEY_HEADER}.",
            headers={"WWW-Authenticate": "ApiKey"},
        )
    else:
        client = f"ip:{client_ip(request)}"

    bucket = rate_bucket(request.method, request.url.path, settings)
    if bucket is None:
        return
    name, limit = bucket
    decision = limiter.check(f"{name}:{client}", limit, clock())
    if not decision.permitido:
        raise HTTPException(
            status.HTTP_429_TOO_MANY_REQUESTS,
            f"Demasiadas peticiones. Intenta de nuevo en {decision.retry_after_s} s.",
            headers={"Retry-After": str(decision.retry_after_s)},
        )
