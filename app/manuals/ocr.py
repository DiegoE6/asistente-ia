"""OCR con visión: las páginas sin texto seleccionable se convierten en imagen y Claude las
transcribe.

La imagen se genera con el lado largo de 1568 px: a ese tamaño Claude no la reduce y cuesta
alrededor de 2,800 tokens de entrada por página tamaño carta.
"""

import base64
from pathlib import Path
from uuid import UUID

import anthropic
import pymupdf
from fastapi import HTTPException, status
from pydantic import BaseModel

from app.config import Settings
from app.llm.cache import cached_system
from app.llm.costs import Uso, add_usage
from app.llm.errors import REFUSAL, LLMError, translate
from app.llm.prompts import OCR_PROMPT, load_prompt
from app.manuals.repository import Manual, ManualRepository
from app.observability.llm import llm_call

MAX_IMAGE_SIDE = 1568


class OcrResult(BaseModel):
    manual_id: UUID
    paginas_procesadas: list[int]
    paginas_pendientes: int
    prompt_version: str
    uso: Uso
    error: str | None = None  # si Claude falló después de procesar al menos una página
    # Fragmentos del manual después de reindexar con las páginas nuevas (None si no se pudo).
    fragmentos_indexados: int | None = None


def render_page_png(pdf_path: Path, numero_pagina: int) -> bytes:
    """Convierte una página (empezando en 1) en PNG con el lado largo de MAX_IMAGE_SIDE px."""
    with pymupdf.open(pdf_path) as document:
        page = document[numero_pagina - 1]
        zoom = MAX_IMAGE_SIDE / max(page.rect.width, page.rect.height)
        pixmap = page.get_pixmap(matrix=pymupdf.Matrix(zoom, zoom))
        return pixmap.tobytes("png")


def transcribe_page(
    client: anthropic.Anthropic, settings: Settings, model: str, png: bytes
) -> tuple[str, Uso]:
    """Manda la imagen a Claude y devuelve el texto transcrito y el uso."""
    prompt = load_prompt(OCR_PROMPT)
    try:
        with llm_call(settings, model, "ocr", prompt_version=prompt.version) as call:
            response = client.messages.create(
                model=model,
                max_tokens=settings.ocr_max_tokens,
                system=cached_system(settings, prompt.texto),
                output_config={"effort": settings.anthropic_effort},
                messages=[
                    {
                        "role": "user",
                        "content": [
                            {
                                "type": "image",
                                "source": {
                                    "type": "base64",
                                    "media_type": "image/png",
                                    "data": base64.standard_b64encode(png).decode("ascii"),
                                },
                            },
                            {"type": "text", "text": "Transcribe this manual page."},
                        ],
                    }
                ],
            )
            uso = call.finish(response.usage, response.stop_reason)
    except anthropic.AnthropicError as exc:
        raise translate(exc) from exc
    if response.stop_reason == "refusal":
        raise LLMError(REFUSAL.status_code, REFUSAL.codigo, REFUSAL.mensaje)
    text = "".join(block.text for block in response.content if block.type == "text")
    return text.replace("\x00", "").strip(), uso


def run_ocr(
    client: anthropic.Anthropic,
    settings: Settings,
    repo: ManualRepository,
    manual: Manual,
    model: str,
    limit: int,
) -> OcrResult:
    """Transcribe hasta `limit` páginas pendientes, guardando cada una al terminarla.

    Si Claude falla en la primera página, responde con el error. Si falla después, se
    conservan las páginas ya pagadas y se devuelve el error en el resultado.
    """
    pdf_path = settings.data_dir / manual.ruta_archivo
    if not pdf_path.exists():
        raise HTTPException(
            status.HTTP_404_NOT_FOUND, "El archivo PDF de este manual ya no existe."
        )

    processed: list[int] = []
    usages: list[Uso] = []
    error: str | None = None
    for numero_pagina in repo.pages_requiring_ocr(manual.id, limit):
        png = render_page_png(pdf_path, numero_pagina)
        try:
            text, uso = transcribe_page(client, settings, model, png)
        except LLMError as exc:
            if not processed:
                raise exc.to_http() from exc
            error = exc.mensaje
            break
        usages.append(uso)
        repo.save_ocr_text(manual.id, numero_pagina, text)
        processed.append(numero_pagina)

    updated = repo.get(manual.id)
    return OcrResult(
        manual_id=manual.id,
        paginas_procesadas=processed,
        paginas_pendientes=updated.paginas_sin_texto if updated else 0,
        prompt_version=OCR_PROMPT,
        uso=add_usage(model, usages),
        error=error,
    )
