"""Indexar un manual: páginas -> Markdown -> fragmentos -> embeddings -> Postgres.

- Páginas con texto del PDF: se vuelven a leer con `pymupdf4llm`, que da Markdown con títulos y
  tablas (el texto plano de la fase 1 los pierde).
- Páginas transcritas por OCR (fase 2): su texto guardado ya viene en Markdown.
- Páginas que siguen pendientes de OCR: no tienen texto y se saltan.
"""

import logging
import time
from pathlib import Path
from typing import Protocol
from uuid import UUID

import pymupdf4llm
from pymupdf4llm.ocr import OCRMode

from app.config import Settings
from app.manuals.repository import Manual, ManualPage
from app.rag.chunking import Chunk, chunk_pages
from app.rag.embeddings import Embedder

logger = logging.getLogger(__name__)


class PagesSource(Protocol):
    def get(self, manual_id: UUID) -> Manual | None: ...

    def list_pages(self, manual_id: UUID) -> list[ManualPage]: ...


class FragmentStore(Protocol):
    def replace_for_manual(
        self, manual_id: UUID, chunks: list[Chunk], embeddings: list[list[float]], model: str
    ) -> int: ...

    def manuals_to_index(self, model: str) -> list[UUID]: ...


def pdf_to_markdown(pdf_path: Path, page_numbers: list[int]) -> dict[int, str]:
    """{numero_pagina: markdown} de las páginas pedidas (empiezan en 1)."""
    if not page_numbers:
        return {}
    chunks = pymupdf4llm.to_markdown(
        str(pdf_path),
        pages=[n - 1 for n in page_numbers],  # pymupdf4llm cuenta desde 0
        page_chunks=True,
        header=False,  # sin encabezados ni pies de página repetidos ("Page 6")
        footer=False,
        use_ocr=OCRMode.NEVER,  # el OCR lo hace Claude (fase 2)
        show_progress=False,
    )
    return {chunk["metadata"]["page_number"]: chunk["text"] for chunk in chunks}


def page_markdowns(settings: Settings, manual: Manual, pages: list[ManualPage]) -> list[tuple]:
    """[(numero_pagina, markdown)] de las páginas con texto, en orden."""
    pdf_pages = [p.numero_pagina for p in pages if p.origen_texto == "pdf" and not p.requiere_ocr]
    pdf_path = settings.data_dir / manual.ruta_archivo
    markdown = pdf_to_markdown(pdf_path, pdf_pages) if pdf_path.exists() else {}
    result = []
    for page in pages:
        if page.requiere_ocr:
            continue
        # Si el PDF ya no está en disco, se usa el texto plano guardado.
        text = markdown.get(page.numero_pagina) if page.origen_texto == "pdf" else None
        result.append((page.numero_pagina, text or page.texto))
    return result


def embedding_text(manual: Manual, chunk: Chunk) -> str:
    """El texto que se convierte en vector lleva el equipo y la sección como contexto."""
    label = manual.equipo_modelo or manual.nombre_archivo
    return f"{label} — {chunk.seccion or ''}\n{chunk.texto}"


def index_manual(
    settings: Settings,
    manuals: PagesSource,
    fragments: FragmentStore,
    embedder: Embedder,
    manual: Manual,
) -> int:
    """Borra y vuelve a crear los fragmentos del manual. Devuelve cuántos quedaron."""
    start = time.perf_counter()
    pages = manuals.list_pages(manual.id)
    chunks = chunk_pages(page_markdowns(settings, manual, pages))
    vectors = embedder.embed_passages([embedding_text(manual, c) for c in chunks]) if chunks else []
    count = fragments.replace_for_manual(manual.id, chunks, vectors, embedder.model_name)
    logger.info(
        "Manual indexado: %s (%d fragmentos en %.1f s)",
        manual.nombre_archivo,
        count,
        time.perf_counter() - start,
    )
    return count


def index_pending(
    settings: Settings,
    manuals: PagesSource,
    fragments: FragmentStore,
    load_embedder,
) -> int:
    """Al arrancar: indexa los manuales sin fragmentos (o con otro modelo de embeddings).

    `load_embedder` se llama solo si hay algo que indexar, para no cargar el modelo de más.
    """
    pending = fragments.manuals_to_index(settings.embeddings_modelo)
    if not pending:
        logger.info("Índice de manuales al día.")
        return 0
    logger.info("Manuales por indexar: %d", len(pending))
    embedder = load_embedder()
    for position, manual_id in enumerate(pending, start=1):
        manual = manuals.get(manual_id)
        if manual is None:
            continue
        logger.info("Indexando %d/%d: %s", position, len(pending), manual.nombre_archivo)
        index_manual(settings, manuals, fragments, embedder, manual)
    return len(pending)
