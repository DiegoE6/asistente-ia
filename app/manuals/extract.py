"""Extracción del texto de un PDF, página por página, con pymupdf.

Si una página casi no tiene texto seleccionable, probablemente es una imagen (escaneo o
diagrama): se marca con `requiere_ocr` para leerla con la visión de Claude en la fase 2.
"""

import re
from dataclasses import dataclass

import pymupdf

from app.uploads import UploadError

PDF_HEADER = b"%PDF-"

# Menos de estos caracteres (sin contar espacios) = la página "casi no tiene texto".
MIN_TEXT_CHARS = 20


@dataclass
class PageText:
    numero_pagina: int  # empieza en 1, como en el visor de PDF
    texto: str
    requiere_ocr: bool


@dataclass
class ExtractedPdf:
    pages: list[PageText]
    subject: str | None  # metadato "Asunto" del PDF; los manuales de ejemplo traen el modelo

    @property
    def pages_without_text(self) -> int:
        return sum(page.requiere_ocr for page in self.pages)


def extract_pdf(data: bytes) -> ExtractedPdf:
    if not data:
        raise UploadError("El archivo está vacío.")
    if not data.startswith(PDF_HEADER):
        raise UploadError("El archivo no es un PDF.")
    try:
        document = pymupdf.open(stream=data, filetype="pdf")
    except Exception as exc:  # pymupdf lanza distintos errores según el daño del archivo
        raise UploadError("El PDF está dañado y no se puede abrir.") from exc
    try:
        if document.needs_pass:
            raise UploadError("El PDF está protegido con contraseña.")
        if document.page_count == 0:
            raise UploadError("El PDF no tiene páginas.")
        pages = []
        for index, page in enumerate(document, start=1):
            # Postgres no acepta el carácter nulo dentro de un texto.
            text = page.get_text().replace("\x00", "").strip()
            visible = len(re.sub(r"\s", "", text))
            pages.append(
                PageText(numero_pagina=index, texto=text, requiere_ocr=visible < MIN_TEXT_CHARS)
            )
        subject = (document.metadata or {}).get("subject") or None
        return ExtractedPdf(pages=pages, subject=subject)
    finally:
        document.close()
