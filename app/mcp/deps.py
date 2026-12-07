"""De dónde saca el servidor MCP cada cosa: búsqueda en manuales, páginas y base activa.

Todo entra a `build_server` por aquí, así las pruebas cambian Postgres y la API por
repositorios en memoria sin tocar el servidor.
"""

import json
import urllib.error
import urllib.request
from collections.abc import Callable, Iterator
from contextlib import AbstractContextManager, contextmanager
from dataclasses import dataclass
from datetime import UTC, datetime
from pathlib import Path
from typing import Protocol
from uuid import UUID

from app.config import Settings
from app.examples import EXAMPLE_PLANT, EXAMPLE_PLANT_NAME
from app.manuals.repository import Manual, ManualPage
from app.rag.search import SearchRequest, SearchResult
from app.sources.readonly import count_tables
from app.sources.repository import Source

API_TIMEOUT_S = 60.0  # la primera búsqueda puede esperar a que la API cargue el modelo


class SearchUnavailable(Exception):
    """La búsqueda no se pudo hacer; el mensaje va tal cual al cliente."""


class ManualLookup(Protocol):
    def list_all(self) -> list[Manual]: ...

    def get_page(self, manual_id: UUID, numero_pagina: int) -> ManualPage | None: ...


ManualSearcher = Callable[[SearchRequest], SearchResult]


@dataclass
class ActiveSource:
    source: Source
    path: Path


@dataclass
class McpDeps:
    settings: Settings
    search: ManualSearcher
    manuals: Callable[[], AbstractContextManager[ManualLookup]]
    active_source: Callable[[], ActiveSource]


# ---------------------------------------------------------------- búsqueda


def api_searcher(
    base_url: str, timeout_s: float = API_TIMEOUT_S, api_key: str | None = None
) -> ManualSearcher:
    """Le pide la búsqueda a la API (`POST /v1/manuales/buscar`), que ya tiene el modelo de
    embeddings en memoria. Así cada proceso stdio pesa ~200 MB en vez de ~860 MB.

    urllib es de la biblioteca estándar: no hace falta otra dependencia para un POST.
    Fase 10: si la API exige keys, manda `api_key` (MCP_API_KEY, permiso lectura).
    """
    url = base_url.rstrip("/") + "/v1/manuales/buscar"
    headers = {"Content-Type": "application/json"}
    if api_key:
        headers["X-API-Key"] = api_key

    def search(request: SearchRequest) -> SearchResult:
        body = request.model_dump_json(exclude_none=True).encode()
        http_request = urllib.request.Request(url, data=body, headers=headers, method="POST")
        try:
            with urllib.request.urlopen(http_request, timeout=timeout_s) as response:
                return SearchResult.model_validate_json(response.read())
        except urllib.error.HTTPError as exc:
            detail = _detail(exc)
            raise SearchUnavailable(
                f"La API respondió {exc.code} al buscar en los manuales"
                + (f": {detail}" if detail else ".")
            ) from exc
        except (urllib.error.URLError, TimeoutError, ConnectionError) as exc:
            raise SearchUnavailable(
                f"La búsqueda en manuales necesita la API levantada en {base_url} "
                "(uv run fastapi dev app/main.py). Las demás herramientas funcionan sin ella."
            ) from exc

    return search


def _detail(exc: urllib.error.HTTPError) -> str:
    try:
        detail = json.loads(exc.read()).get("detail")
    except (ValueError, AttributeError, OSError):
        return ""
    return detail if isinstance(detail, str) else ""


def local_searcher(settings: Settings) -> ManualSearcher:
    """Búsqueda en el mismo proceso: para el transporte HTTP montado dentro de la API, que ya
    tiene el modelo cargado (lru_cache), así que no ocupa RAM extra."""
    from app.db import connect
    from app.rag.embeddings import get_embedder_loader, get_reranker
    from app.rag.repository import FragmentRepository
    from app.rag.search import search as run_search

    load_embedder = get_embedder_loader(settings)
    load_reranker = get_reranker(settings)

    def search(request: SearchRequest) -> SearchResult:
        from fastapi import HTTPException

        try:
            embedder = load_embedder()
        except HTTPException as exc:
            raise SearchUnavailable(str(exc.detail)) from exc
        with connect() as conn:
            return run_search(settings, FragmentRepository(conn), embedder, load_reranker, request)

    return search


# ---------------------------------------------------------------- Postgres y base activa


@contextmanager
def postgres_manuals() -> Iterator[ManualLookup]:
    """Una conexión por lectura: las herramientas corren en hilos distintos y una conexión de
    psycopg no se comparte entre hilos."""
    from app.db import connect
    from app.manuals.repository import ManualRepository

    with connect() as conn:
        yield ManualRepository(conn)


def example_source(settings: Settings) -> ActiveSource:
    """La planta de ejemplo directo del disco: el historial funciona aunque Postgres no esté."""
    path = settings.data_dir / EXAMPLE_PLANT
    if not path.exists():
        raise LookupError("No se encontró la planta de ejemplo.")
    source = Source(
        id=UUID(int=0),
        nombre=EXAMPLE_PLANT_NAME,
        tipo="ejemplo",
        formato_original="sqlite",
        ruta_archivo=EXAMPLE_PLANT,
        tamano_bytes=path.stat().st_size,
        num_tablas=count_tables(path),
        creado_en=datetime.fromtimestamp(path.stat().st_mtime, UTC),
    )
    return ActiveSource(source=source, path=path)


def configured_source(settings: Settings) -> Callable[[], ActiveSource]:
    """MCP_FUENTE_ID vacío = planta de ejemplo; con valor, la fuente registrada en Postgres."""

    def resolve() -> ActiveSource:
        if not settings.mcp_fuente_id.strip():
            return example_source(settings)
        try:
            source_id = UUID(settings.mcp_fuente_id.strip())
        except ValueError as exc:
            raise LookupError("MCP_FUENTE_ID no es un id válido (UUID).") from exc
        from app.db import connect
        from app.sources.repository import SourceRepository

        with connect() as conn:
            source = SourceRepository(conn).get(source_id)
        if source is None:
            raise LookupError("MCP_FUENTE_ID no corresponde a ninguna fuente registrada.")
        return ActiveSource(source=source, path=settings.data_dir / source.ruta_archivo)

    return resolve


def default_deps(settings: Settings, *, in_process_search: bool = False) -> McpDeps:
    return McpDeps(
        settings=settings,
        search=local_searcher(settings)
        if in_process_search
        else api_searcher(
            settings.mcp_api_url,
            api_key=settings.mcp_api_key.get_secret_value() if settings.mcp_api_key else None,
        ),
        manuals=postgres_manuals,
        active_source=configured_source(settings),
    )
