"""Embedder, reranker y repositorio de fragmentos falsos: deterministas, sin modelos ni Postgres.

El embedder falso es una "bolsa de palabras": cada palabra suma 1 en una posición calculada
con un hash. Dos textos con palabras en común quedan cerca, así que las búsquedas de las
pruebas tienen sentido (aunque no entiende idiomas como el modelo real).
"""

import hashlib
import math
from uuid import UUID, uuid4

from app.rag.chunking import Chunk
from app.rag.repository import Filters, Hit, text_query_terms
from tests.fakes import FakeManualRepository

DIM = 768


def _terms(text: str) -> list[str]:
    return text_query_terms(text)


class FakeEmbedder:
    model_name = "fake-embedder"

    def __init__(self) -> None:
        self.calls = 0

    def _embed(self, text: str) -> list[float]:
        vector = [0.0] * DIM
        for term in _terms(text):
            slot = int(hashlib.md5(term.encode()).hexdigest(), 16) % DIM
            vector[slot] += 1.0
        norm = math.sqrt(sum(v * v for v in vector)) or 1.0
        return [v / norm for v in vector]

    def embed_passages(self, texts: list[str]) -> list[list[float]]:
        self.calls += 1
        return [self._embed(text) for text in texts]

    def embed_query(self, text: str) -> list[float]:
        self.calls += 1
        return self._embed(text)


class FakeReranker:
    """Logit = palabras de la pregunta que aparecen en el texto, menos 2 (puede ser negativo)."""

    def __init__(self) -> None:
        self.calls = 0

    def score(self, query: str, texts: list[str]) -> list[float]:
        self.calls += 1
        query_terms = set(_terms(query))
        return [float(len(query_terms & set(_terms(text))) - 2) for text in texts]


class FakeFragmentRepository:
    def __init__(self, manuals: FakeManualRepository) -> None:
        self.manuals = manuals
        self.rows: list[dict] = []

    def replace_for_manual(
        self, manual_id: UUID, chunks: list[Chunk], embeddings: list[list[float]], model: str
    ) -> int:
        self.rows = [row for row in self.rows if row["manual_id"] != manual_id]
        for chunk, embedding in zip(chunks, embeddings, strict=True):
            self.rows.append(
                {
                    "id": uuid4(),
                    "manual_id": manual_id,
                    "chunk": chunk,
                    "model": model,
                    "embedding": embedding,
                }
            )
        return len(chunks)

    def for_manual(self, manual_id: UUID) -> list[dict]:
        return [row for row in self.rows if row["manual_id"] == manual_id]

    def manuals_to_index(self, model: str) -> list[UUID]:
        indexed = {row["manual_id"] for row in self.rows if row["model"] == model}
        with_text = {m for (m, _), p in self.manuals.pages.items() if not p.requiere_ocr}
        return [m for m in self.manuals.items if m in with_text and m not in indexed]

    def _matches(self, row: dict, filters: Filters) -> bool:
        manual = self.manuals.items.get(row["manual_id"])
        if manual is None:
            return False
        if filters.manual_id is not None and row["manual_id"] != filters.manual_id:
            return False
        wanted = (filters.equipo_modelo or "").strip().lower()
        return not wanted or (manual.equipo_modelo or "").lower() == wanted

    def _hit(self, row: dict, score: float) -> Hit:
        manual = self.manuals.items[row["manual_id"]]
        chunk: Chunk = row["chunk"]
        return Hit(
            fragmento_id=row["id"],
            manual_id=row["manual_id"],
            manual=manual.nombre_archivo,
            equipo_modelo=manual.equipo_modelo,
            numero_pagina=chunk.numero_pagina,
            seccion=chunk.seccion,
            texto=chunk.texto,
            puntaje=score,
        )

    def search_vector(self, embedding: list[float], limit: int, filters: Filters) -> list[Hit]:
        scored = [
            (sum(a * b for a, b in zip(embedding, row["embedding"], strict=True)), row)
            for row in self.rows
            if self._matches(row, filters)
        ]
        scored.sort(key=lambda pair: pair[0], reverse=True)
        return [self._hit(row, score) for score, row in scored[:limit]]

    def search_text(self, terms: list[str], limit: int, filters: Filters) -> list[Hit]:
        scored = []
        for row in self.rows:
            if not self._matches(row, filters):
                continue
            chunk: Chunk = row["chunk"]
            found = set(_terms(f"{chunk.seccion or ''} {chunk.texto}"))
            matched = sum(term in found for term in terms)
            if matched:
                scored.append((float(matched), row))
        scored.sort(key=lambda pair: pair[0], reverse=True)
        return [self._hit(row, score) for score, row in scored[:limit]]
