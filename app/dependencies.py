"""Dependencias de FastAPI compartidas por los routers.

Los routers piden el repositorio con `Depends(get_source_repository)`; en las pruebas se
reemplaza con `app.dependency_overrides` por uno en memoria, sin Postgres.
"""

from typing import Annotated

import psycopg
from fastapi import Depends

from app.config import Settings, get_settings
from app.db import get_db
from app.manuals.repository import ManualRepository
from app.rag.repository import FragmentRepository
from app.sources.repository import SourceRepository

SettingsDep = Annotated[Settings, Depends(get_settings)]


def get_source_repository(conn: Annotated[psycopg.Connection, Depends(get_db)]) -> SourceRepository:
    return SourceRepository(conn)


def get_manual_repository(conn: Annotated[psycopg.Connection, Depends(get_db)]) -> ManualRepository:
    return ManualRepository(conn)


def get_fragment_repository(
    conn: Annotated[psycopg.Connection, Depends(get_db)],
) -> FragmentRepository:
    return FragmentRepository(conn)


SourceRepoDep = Annotated[SourceRepository, Depends(get_source_repository)]
ManualRepoDep = Annotated[ManualRepository, Depends(get_manual_repository)]
FragmentRepoDep = Annotated[FragmentRepository, Depends(get_fragment_repository)]
