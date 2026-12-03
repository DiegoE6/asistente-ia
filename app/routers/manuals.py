"""Endpoints de manuales de equipos (PDF)."""

from typing import Annotated
from uuid import UUID, uuid4

from fastapi import APIRouter, Form, HTTPException, Query, UploadFile, status

from app.dependencies import ManualRepoDep, SettingsDep
from app.llm.client import LLMClientDep, resolve_model
from app.manuals.extract import extract_pdf
from app.manuals.ocr import OcrResult, run_ocr
from app.manuals.repository import Manual, ManualPage
from app.uploads import UploadError, read_upload

router = APIRouter(prefix="/v1/manuales", tags=["manuales"])

EXAMPLE_PREFIX = "ejemplo/"


def _get_or_404(repo: ManualRepoDep, manual_id: UUID) -> Manual:
    manual = repo.get(manual_id)
    if manual is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "No existe un manual con ese id.")
    return manual


@router.post("", response_model=Manual, status_code=status.HTTP_201_CREATED)
def upload_manual(
    file: UploadFile,
    settings: SettingsDep,
    repo: ManualRepoDep,
    equipo_modelo: Annotated[str | None, Form()] = None,
    idioma: Annotated[str | None, Form()] = None,
) -> Manual:
    """Sube un manual en PDF y extrae el texto de cada página.

    Las páginas casi sin texto (imágenes o escaneos) quedan con `requiere_ocr = true`.
    """
    filename = file.filename or "manual.pdf"
    data = read_upload(file, settings.max_upload_mb)
    try:
        extracted = extract_pdf(data)
    except UploadError as exc:
        raise HTTPException(exc.status_code, exc.message) from exc

    manual_id = uuid4()
    relative = f"manuales/{manual_id}.pdf"  # el nombre original nunca se usa como ruta
    dest = settings.data_dir / relative
    dest.parent.mkdir(parents=True, exist_ok=True)
    dest.write_bytes(data)
    try:
        return repo.create(
            manual_id=manual_id,
            nombre_archivo=filename,
            equipo_modelo=equipo_modelo or None,
            idioma=idioma or None,
            ruta_archivo=relative,
            pages=extracted.pages,
        )
    except Exception:
        dest.unlink(missing_ok=True)  # sin registro, el archivo quedaría huérfano
        raise


@router.get("", response_model=list[Manual])
def list_manuals(repo: ManualRepoDep) -> list[Manual]:
    """Lista los manuales con su número de páginas y cuántas requieren OCR."""
    return repo.list_all()


@router.get("/{manual_id}/paginas/{numero_pagina}", response_model=ManualPage)
def get_page(manual_id: UUID, numero_pagina: int, repo: ManualRepoDep) -> ManualPage:
    manual = _get_or_404(repo, manual_id)
    page = repo.get_page(manual_id, numero_pagina)
    if page is None:
        raise HTTPException(
            status.HTTP_404_NOT_FOUND,
            f"El manual tiene {manual.num_paginas} páginas; no existe la página {numero_pagina}.",
        )
    return page


@router.post("/{manual_id}/ocr", response_model=OcrResult)
def ocr_manual(
    manual_id: UUID,
    settings: SettingsDep,
    repo: ManualRepoDep,
    client: LLMClientDep,
    limite: Annotated[int | None, Query(ge=1, description="Páginas a procesar")] = None,
    modelo: str | None = None,
) -> OcrResult:
    """Transcribe con la visión de Claude las páginas marcadas con `requiere_ocr`.

    Procesa como máximo `OCR_MAX_PAGINAS` páginas por llamada (default 5); si quedan más,
    vuelve a llamar. Devuelve las páginas procesadas, las pendientes y el costo total.
    """
    manual = _get_or_404(repo, manual_id)
    model = resolve_model(settings, modelo)
    limit = min(limite or settings.ocr_max_paginas, settings.ocr_max_paginas)
    return run_ocr(client, settings, repo, manual, model, limit)


@router.delete("/{manual_id}", status_code=status.HTTP_204_NO_CONTENT)
def delete_manual(manual_id: UUID, settings: SettingsDep, repo: ManualRepoDep) -> None:
    """Borra el manual y sus páginas.

    Los PDF de ejemplo viven en el repo y no se borran del disco: el registro se quita y el
    manual se vuelve a cargar la próxima vez que arranque la app.
    """
    manual = _get_or_404(repo, manual_id)
    repo.delete(manual_id)
    if not manual.ruta_archivo.startswith(EXAMPLE_PREFIX):
        (settings.data_dir / manual.ruta_archivo).unlink(missing_ok=True)
