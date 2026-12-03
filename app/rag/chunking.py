"""Divide las páginas de un manual (en Markdown) en fragmentos para la búsqueda.

Reglas:
- Un fragmento nunca cruza de página, para que la cita de página sea exacta.
- Cada título de nivel 1 o 2 (`#`, `##`) empieza un fragmento nuevo y es su `seccion`. Si una
  página empieza sin título, la sección continúa la de la página anterior.
- Los bloques (párrafos, listas, tablas) se juntan hasta ~MAX_TOKENS; el siguiente fragmento
  repite el último párrafo corto (traslape) para no perder contexto en el corte.
- Una tabla nunca se parte entre fragmentos; si sola pasa del límite, se parte por filas y
  cada parte repite el encabezado.
"""

import math
import re
from dataclasses import dataclass, field

MAX_TOKENS = 450
OVERLAP_TOKENS = 60
SECTION_LEVEL = 2  # '#' y '##' son secciones; '###' en adelante se queda como texto

HEADING_RE = re.compile(r"^(#{1,6})\s+(.*)$")


@dataclass
class Chunk:
    numero_pagina: int
    seccion: str | None
    texto: str
    tokens: int


@dataclass
class _Block:
    text: str
    is_table: bool = False
    heading: str | None = None  # texto limpio si el bloque es un título de sección

    @property
    def tokens(self) -> int:
        return approx_tokens(self.text)


@dataclass
class _Builder:
    page: int
    section: str | None
    blocks: list[_Block] = field(default_factory=list)

    @property
    def tokens(self) -> int:
        return sum(block.tokens for block in self.blocks)


def approx_tokens(text: str) -> int:
    """Aproximación usual: ~4 caracteres por token en inglés."""
    return math.ceil(len(text) / 4)


def clean_heading(text: str) -> str:
    """'**6.3 E-214 - Main motor** ' -> '6.3 E-214 - Main motor'."""
    return re.sub(r"\s+", " ", text.replace("**", "").replace("__", "")).strip()


def _split_blocks(markdown: str) -> list[_Block]:
    """Separa el Markdown en títulos, tablas (líneas que empiezan con '|') y párrafos."""
    blocks: list[_Block] = []
    paragraph: list[str] = []
    table: list[str] = []

    def flush_paragraph() -> None:
        if paragraph:
            blocks.append(_Block("\n".join(paragraph).strip()))
            paragraph.clear()

    def flush_table() -> None:
        if table:
            blocks.append(_Block("\n".join(table), is_table=True))
            table.clear()

    for raw in markdown.splitlines():
        line = raw.rstrip()
        stripped = line.strip()
        if stripped.startswith("|"):
            flush_paragraph()
            table.append(stripped)
            continue
        flush_table()
        heading = HEADING_RE.match(stripped)
        if heading:
            flush_paragraph()
            level, title = len(heading.group(1)), clean_heading(heading.group(2))
            if title:
                blocks.append(_Block(stripped, heading=title if level <= SECTION_LEVEL else None))
        elif not stripped:
            flush_paragraph()
        else:
            paragraph.append(stripped)
    flush_paragraph()
    flush_table()
    return [block for block in blocks if block.text]


def _split_table(block: _Block, max_tokens: int) -> list[_Block]:
    """Una tabla que no cabe se parte por filas, repitiendo encabezado y separador."""
    lines = block.text.splitlines()
    has_header = len(lines) >= 2 and re.fullmatch(r"\|[\s:|-]+\|?", lines[1]) is not None
    header = lines[:2] if has_header else []
    rows = lines[2:] if has_header else lines
    parts: list[_Block] = []
    current: list[str] = []
    for row in rows:
        candidate = "\n".join([*header, *current, row])
        if current and approx_tokens(candidate) > max_tokens:
            parts.append(_Block("\n".join([*header, *current]), is_table=True))
            current = []
        current.append(row)
    if current:
        parts.append(_Block("\n".join([*header, *current]), is_table=True))
    return parts


def _split_paragraph(block: _Block, max_tokens: int) -> list[_Block]:
    """Un párrafo enorme (raro en manuales) se parte por palabras."""
    words = block.text.split()
    parts: list[_Block] = []
    current: list[str] = []
    for word in words:
        if current and approx_tokens(" ".join([*current, word])) > max_tokens:
            parts.append(_Block(" ".join(current)))
            current = []
        current.append(word)
    if current:
        parts.append(_Block(" ".join(current)))
    return parts


def chunk_pages(pages: list[tuple[int, str]], max_tokens: int = MAX_TOKENS) -> list[Chunk]:
    """Recibe [(numero_pagina, markdown)] en orden y devuelve los fragmentos."""
    chunks: list[Chunk] = []
    section: str | None = None

    def emit(current: _Builder) -> None:
        if any(not block.heading for block in current.blocks):  # no solo un título suelto
            text = "\n\n".join(block.text for block in current.blocks)
            chunks.append(Chunk(current.page, current.section, text, approx_tokens(text)))

    for page_number, markdown in pages:
        builder = _Builder(page_number, section)
        for block in _split_blocks(markdown):
            if block.heading:
                emit(builder)
                section = block.heading
                builder = _Builder(page_number, section, [block])
                continue
            if block.tokens > max_tokens:
                pieces = (_split_table if block.is_table else _split_paragraph)(block, max_tokens)
            else:
                pieces = [block]
            for piece in pieces:
                if builder.blocks and builder.tokens + piece.tokens > max_tokens:
                    emit(builder)
                    last = builder.blocks[-1]
                    overlap = (
                        [last]
                        if not last.is_table and not last.heading and last.tokens <= OVERLAP_TOKENS
                        else []
                    )
                    if overlap and overlap[0].tokens + piece.tokens > max_tokens:
                        overlap = []
                    builder = _Builder(page_number, section, overlap)
                builder.blocks.append(piece)
        emit(builder)
    return chunks
