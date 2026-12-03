"""Endpoints de manuales de equipos (PDF): carga, OCR, búsqueda y preguntas con cita."""

import logging
from typing import Annotated
from uuid import UUID, uuid4

from fastapi import APIRouter, Form, HTTPException, Query, UploadFile, status

from app.config import Settings
from app.dependencies import FragmentRepoDep, ManualRepoDep, SettingsDep
from app.llm.client import LLMClientDep, resolve_model
from app.manuals.extract import extract_pdf
from app.manuals.ocr import OcrResult, run_ocr
from app.manuals.repository import Manual, ManualPage, ManualRepository
from app.rag.answer import AskRequest, AskResponse, ask
from app.rag.embeddings import EmbedderDep, EmbedderLoaderDep, RerankerDep
from app.rag.indexing import index_manual
from app.rag.repository import FragmentRepository
from app.rag.search import SearchRequest, SearchResult, search
from app.uploads import UploadError, read_upload

logger = logging.getLogger(__name__)

router = APIRouter(prefix="/v1/manuales", tags=["manuales"])

EXAMPLE_PREFIX = "ejemplo/"


def _get_or_404(repo: ManualRepoDep, manual_id: UUID) -> Manual:
    manual = repo.get(manual_id)
    if manual is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "No existe un manual con ese id.")
    return manual


def _try_index(
    settings: Settings,
    manuals: ManualRepository,
    fragments: FragmentRepository,
    load_embedder,
    manual: Manual,
) -> int | None:
    """Indexa el manual sin hacer fallar la petición: si el modelo no está disponible, el
    manual queda guardado y se indexa al arrancar o con POST /{id}/reindexar."""
    try:
        return index_manual(settings, manuals, fragments, load_embedder(), manual)
    except Exception as exc:
        logger.warning("No se pudo indexar %s: %s", manual.nombre_archivo, exc)
        return None


@router.post("", response_model=Manual, status_code=status.HTTP_201_CREATED)
def upload_manual(
    file: UploadFile,
    settings: SettingsDep,
    repo: ManualRepoDep,
    fragments: FragmentRepoDep,
    load_embedder: EmbedderLoaderDep,
    equipo_modelo: Annotated[str | None, Form()] = None,
    idioma: Annotated[str | None, Form()] = None,
) -> Manual:
    """Sube un manual en PDF y extrae el texto de cada página.

    Las páginas casi sin texto (imágenes o escaneos) quedan con `requiere_ocr = true`.
    Al terminar, el manual se divide en fragmentos y se indexa para la búsqueda.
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
        manual = repo.create(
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
    _try_index(settings, repo, fragments, load_embedder, manual)
    return manual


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
    fragments: FragmentRepoDep,
    load_embedder: EmbedderLoaderDep,
    client: LLMClientDep,
    limite: Annotated[int | None, Query(ge=1, description="Páginas a procesar")] = None,
    modelo: str | None = None,
) -> OcrResult:
    """Transcribe con la visión de Claude las páginas marcadas con `requiere_ocr`.

    Procesa como máximo `OCR_MAX_PAGINAS` páginas por llamada (default 5); si quedan más,
    vuelve a llamar. Devuelve las páginas procesadas, las pendientes y el costo total.
    Si se transcribió alguna página, el manual se reindexa para que entre en la búsqueda.
    """
    manual = _get_or_404(repo, manual_id)
    model = resolve_model(settings, modelo)
    limit = min(limite or settings.ocr_max_paginas, settings.ocr_max_paginas)
    result = run_ocr(client, settings, repo, manual, model, limit)
    if result.paginas_procesadas:
        result.fragmentos_indexados = _try_index(settings, repo, fragments, load_embedder, manual)
    return result


@router.post("/{manual_id}/reindexar")
def reindex_manual(
    manual_id: UUID,
    settings: SettingsDep,
    repo: ManualRepoDep,
    fragments: FragmentRepoDep,
    embedder: EmbedderDep,
) -> dict[str, int]:
    """Borra los fragmentos del manual y los vuelve a crear (no usa Claude, $0)."""
    manual = _get_or_404(repo, manual_id)
    return {"fragmentos": index_manual(settings, repo, fragments, embedder, manual)}


@router.post("/buscar", response_model=SearchResult)
def search_manuals(
    request: SearchRequest,
    settings: SettingsDep,
    fragments: FragmentRepoDep,
    embedder: EmbedderDep,
    load_reranker: RerankerDep,
) -> SearchResult:
    """Busca fragmentos de los manuales. No usa Claude ($0).

    - `modo`: `vector` (por significado), `texto` (términos exactos como E-214) o `hibrido`.
    - `rerank`: reordena los candidatos con un modelo que lee pregunta y fragmento juntos.
    - `relevante`: si el mejor resultado pasa el umbral (`RAG_UMBRAL`).
    """
    return search(settings, fragments, embedder, load_reranker, request)


@router.post("/preguntar", response_model=AskResponse)
def ask_manuals(
    request: AskRequest,
    settings: SettingsDep,
    fragments: FragmentRepoDep,
    embedder: EmbedderDep,
    load_reranker: RerankerDep,
    client: LLMClientDep,
) -> AskResponse:
    """Responde con los manuales, citando manual y página en `citas`.

    Si la búsqueda no encuentra nada relevante, responde `encontrado: false` sin llamar a
    Claude ($0).
    """
    return ask(client, settings, fragments, embedder, load_reranker, request)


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
