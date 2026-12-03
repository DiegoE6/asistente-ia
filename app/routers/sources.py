"""Endpoints de fuentes de datos (bases de historial de planta)."""

from uuid import UUID, uuid4

from fastapi import APIRouter, HTTPException, UploadFile, status
from pydantic import BaseModel

from app.dependencies import SettingsDep, SourceRepoDep
from app.sources.convert import convert_to_sqlite, detect_format
from app.sources.equipment import Equipment, find_equipment
from app.sources.readonly import TableSchema, read_schema
from app.sources.repository import Source
from app.uploads import UploadError, read_upload

router = APIRouter(prefix="/v1/fuentes", tags=["fuentes"])


class SourceSchema(BaseModel):
    fuente_id: UUID
    nombre: str
    tablas: list[TableSchema]


def _get_or_404(repo: SourceRepoDep, source_id: UUID) -> Source:
    source = repo.get(source_id)
    if source is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "No existe una fuente con ese id.")
    return source


@router.post("", response_model=Source, status_code=status.HTTP_201_CREATED)
def upload_source(file: UploadFile, settings: SettingsDep, repo: SourceRepoDep) -> Source:
    """Sube una base: SQLite (.sqlite, .db), CSV o Excel (.xlsx). Se guarda como SQLite."""
    filename = file.filename or ""
    try:
        fmt = detect_format(filename)
        data = read_upload(file, settings.max_upload_mb)
        source_id = uuid4()
        # El nombre original solo se guarda como texto; la ruta se arma con el uuid.
        relative = f"fuentes/{source_id}.sqlite"
        dest = settings.data_dir / relative
        num_tables = convert_to_sqlite(data, fmt, filename, dest)
    except UploadError as exc:
        raise HTTPException(exc.status_code, exc.message) from exc

    try:
        return repo.create(
            source_id=source_id,
            nombre=filename,
            tipo="subida",
            formato_original=fmt,
            ruta_archivo=relative,
            tamano_bytes=dest.stat().st_size,
            num_tablas=num_tables,
        )
    except Exception:
        dest.unlink(missing_ok=True)  # sin registro, el archivo quedaría huérfano
        raise


@router.get("", response_model=list[Source])
def list_sources(repo: SourceRepoDep) -> list[Source]:
    return repo.list_all()


@router.get("/{source_id}/esquema", response_model=SourceSchema)
def get_schema(source_id: UUID, settings: SettingsDep, repo: SourceRepoDep) -> SourceSchema:
    """Tablas, columnas con tipo, número de filas y hasta 5 filas de muestra (solo lectura)."""
    source = _get_or_404(repo, source_id)
    path = settings.data_dir / source.ruta_archivo
    if not path.exists():
        raise HTTPException(status.HTTP_404_NOT_FOUND, "El archivo de esta fuente ya no existe.")
    return SourceSchema(fuente_id=source.id, nombre=source.nombre, tablas=read_schema(path))


@router.get("/{source_id}/equipos/{codigo}", response_model=Equipment)
def get_equipment(
    source_id: UUID, codigo: str, settings: SettingsDep, repo: SourceRepoDep
) -> Equipment:
    """Nombre, tipo, modelo, línea y área de un equipo, de la tabla `equipos` (solo lectura).

    404 si no existe o si la base no tiene una tabla `equipos` con esas columnas.
    """
    source = _get_or_404(repo, source_id)
    equipment = find_equipment(settings.data_dir / source.ruta_archivo, codigo)
    if equipment is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, f"No encontré el equipo {codigo}.")
    return equipment


@router.delete("/{source_id}", status_code=status.HTTP_204_NO_CONTENT)
def delete_source(source_id: UUID, settings: SettingsDep, repo: SourceRepoDep) -> None:
    source = _get_or_404(repo, source_id)
    if source.tipo == "ejemplo":
        raise HTTPException(status.HTTP_409_CONFLICT, "La planta de ejemplo no se puede borrar.")
    repo.delete(source_id)
    (settings.data_dir / source.ruta_archivo).unlink(missing_ok=True)
