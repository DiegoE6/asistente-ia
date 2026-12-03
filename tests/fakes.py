"""Repositorios en memoria con la misma interfaz que los de Postgres, para probar sin base."""

from datetime import UTC, datetime
from uuid import UUID

from app.manuals.extract import PageText
from app.manuals.repository import Manual, ManualPage
from app.sources.repository import Source


class FakeSourceRepository:
    def __init__(self) -> None:
        self.items: dict[UUID, Source] = {}

    def list_all(self) -> list[Source]:
        return list(self.items.values())

    def get(self, source_id: UUID) -> Source | None:
        return self.items.get(source_id)

    def get_by_path(self, ruta_archivo: str) -> Source | None:
        return next((s for s in self.items.values() if s.ruta_archivo == ruta_archivo), None)

    def create(self, *, source_id: UUID, **fields) -> Source:
        source = Source(id=source_id, creado_en=datetime.now(UTC), **fields)
        self.items[source_id] = source
        return source

    def delete(self, source_id: UUID) -> None:
        self.items.pop(source_id, None)


class FakeManualRepository:
    def __init__(self) -> None:
        self.items: dict[UUID, Manual] = {}
        self.pages: dict[tuple[UUID, int], ManualPage] = {}

    def list_all(self) -> list[Manual]:
        return list(self.items.values())

    def get(self, manual_id: UUID) -> Manual | None:
        return self.items.get(manual_id)

    def get_by_path(self, ruta_archivo: str) -> Manual | None:
        return next((m for m in self.items.values() if m.ruta_archivo == ruta_archivo), None)

    def create(self, *, manual_id: UUID, pages: list[PageText], **fields) -> Manual:
        manual = Manual(
            id=manual_id,
            num_paginas=len(pages),
            paginas_sin_texto=sum(p.requiere_ocr for p in pages),
            creado_en=datetime.now(UTC),
            **fields,
        )
        self.items[manual_id] = manual
        for p in pages:
            self.pages[(manual_id, p.numero_pagina)] = ManualPage(
                manual_id=manual_id,
                numero_pagina=p.numero_pagina,
                texto=p.texto,
                requiere_ocr=p.requiere_ocr,
            )
        return manual

    def get_page(self, manual_id: UUID, numero_pagina: int) -> ManualPage | None:
        return self.pages.get((manual_id, numero_pagina))

    def list_pages(self, manual_id: UUID) -> list[ManualPage]:
        return [
            p for (m, _), p in sorted(self.pages.items(), key=lambda kv: kv[0][1]) if m == manual_id
        ]

    def pages_requiring_ocr(self, manual_id: UUID, limit: int) -> list[int]:
        pending = sorted(n for (m, n), p in self.pages.items() if m == manual_id and p.requiere_ocr)
        return pending[:limit]

    def save_ocr_text(self, manual_id: UUID, numero_pagina: int, texto: str) -> None:
        page = self.pages[(manual_id, numero_pagina)]
        self.pages[(manual_id, numero_pagina)] = page.model_copy(
            update={"texto": texto, "requiere_ocr": False, "origen_texto": "ocr"}
        )
        pending = sum(1 for (m, _), p in self.pages.items() if m == manual_id and p.requiere_ocr)
        self.items[manual_id] = self.items[manual_id].model_copy(
            update={"paginas_sin_texto": pending}
        )

    def delete(self, manual_id: UUID) -> None:
        self.items.pop(manual_id, None)
        self.pages = {k: v for k, v in self.pages.items() if k[0] != manual_id}
