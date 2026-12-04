"""Modelos locales de embeddings y de reranking (fastembed + onnxruntime, sin GPU).

Un *embedding* es una lista de números (aquí 768) que representa el significado de un texto:
textos que dicen lo mismo quedan cerca aunque usen otras palabras. Con un modelo multilingüe,
"rodamiento" y "bearing" caen en la misma zona, así que una pregunta en español encuentra el
párrafo del manual en inglés sin traducir nada.

Un *reranker* (cross-encoder) lee la pregunta y el fragmento juntos y da un puntaje de qué tan
bien lo responde. Es más preciso que comparar vectores, pero más lento: por eso solo se aplica
a los ~20 mejores candidatos.

`fastembed` se importa dentro de las funciones: así las pruebas y el CI nunca cargan ni
descargan un modelo (usan los falsos de `tests/fake_rag.py`).
"""

import logging
import math
import os
import time
from collections.abc import Callable
from functools import lru_cache
from pathlib import Path
from typing import Annotated, Protocol

from fastapi import Depends, HTTPException, status

from app.config import Settings, get_settings

logger = logging.getLogger(__name__)

# Los modelos se bajan de Hugging Face. Su descargador nuevo (hf-xet) se quedó trabado en
# Windows a la mitad del archivo; con la descarga HTTP normal el modelo baja en segundos.
# Va antes de importar fastembed porque huggingface_hub lee esta variable al importarse.
# setdefault: si la defines como variable de entorno del sistema, se respeta tu valor.
os.environ.setdefault("HF_HUB_DISABLE_XET", "1")

UNAVAILABLE_MESSAGE = (
    "La búsqueda en manuales no está disponible: no se pudo cargar el modelo {model}. "
    "Revisa la conexión a internet la primera vez (se descarga) y los logs del servidor."
)


class Embedder(Protocol):
    model_name: str

    def embed_passages(self, texts: list[str]) -> list[list[float]]: ...

    def embed_query(self, text: str) -> list[float]: ...


class Reranker(Protocol):
    def score(self, query: str, texts: list[str]) -> list[float]:
        """Un logit por texto (puede ser negativo); se pasa por `sigmoid` para tener 0 a 1."""
        ...


def sigmoid(logit: float) -> float:
    """Convierte el logit del reranker en un número entre 0 y 1."""
    return 1 / (1 + math.exp(-logit))


def _announce(kind: str, model_name: str, size_gb: float | None, cache_dir: Path) -> float:
    size = f"~{size_gb:.2f} GB" if size_gb else "varios cientos de MB"
    logger.info(
        "Cargando modelo de %s %s. Si es la primera vez se descarga (%s) a %s; puede tardar "
        "varios minutos.",
        kind,
        model_name,
        size,
        cache_dir.resolve(),
    )
    return time.perf_counter()


def _size_gb(models: list[dict], model_name: str) -> float | None:
    return next((m.get("size_in_GB") for m in models if m["model"] == model_name), None)


class FastEmbedEmbedder:
    def __init__(self, model_name: str, cache_dir: Path) -> None:
        from fastembed import TextEmbedding

        start = _announce(
            "embeddings",
            model_name,
            _size_gb(TextEmbedding.list_supported_models(), model_name),
            cache_dir,
        )
        self.model_name = model_name
        self._model = TextEmbedding(model_name=model_name, cache_dir=str(cache_dir))
        logger.info("Modelo %s listo en %.1f s", model_name, time.perf_counter() - start)

    def embed_passages(self, texts: list[str]) -> list[list[float]]:
        # passage_embed / query_embed agregan los prefijos que el modelo necesite (este no usa).
        return [vector.tolist() for vector in self._model.passage_embed(texts)]

    def embed_query(self, text: str) -> list[float]:
        return next(iter(self._model.query_embed(text))).tolist()


class FastEmbedReranker:
    """Cross-encoder ONNX en CPU. Lo que más pesa en su latencia (fase 8):

    - `max_tokens`: cada par pregunta + fragmento se corta a este largo. El costo de atención
      crece con el cuadrado del largo, así que 256 en vez de 512 tarda mucho menos; los
      fragmentos de manual caben casi completos (RAG_MAX_CARACTERES=1000, ~250 tokens).
    - `threads`: hilos de onnxruntime (None = los que él decida).
    - `batch_size`: cuántos pares van juntos en cada pasada del modelo.
    """

    def __init__(
        self,
        model_name: str,
        cache_dir: Path,
        threads: int | None = None,
        max_tokens: int = 512,
        batch_size: int = 32,
    ) -> None:
        from fastembed.rerank.cross_encoder import TextCrossEncoder

        start = _announce(
            "reranking",
            model_name,
            _size_gb(TextCrossEncoder.list_supported_models(), model_name),
            cache_dir,
        )
        self._model = TextCrossEncoder(
            model_name=model_name, cache_dir=str(cache_dir), threads=threads
        )
        self._batch_size = batch_size
        # fastembed no expone el largo máximo: se ajusta el tokenizer (de la biblioteca
        # `tokenizers`) que usa por dentro. "longest_first" recorta primero el texto más largo
        # del par (el fragmento), no la pregunta.
        inner = self._model.model
        inner._ensure_tokenizer()
        inner.tokenizer.enable_truncation(max_length=max_tokens, strategy="longest_first")
        logger.info("Modelo %s listo en %.1f s", model_name, time.perf_counter() - start)

    def score(self, query: str, texts: list[str]) -> list[float]:
        return [
            float(value) for value in self._model.rerank(query, texts, batch_size=self._batch_size)
        ]


# lru_cache: el modelo se carga una sola vez por proceso y se reutiliza en cada petición.
@lru_cache
def load_embedder(model_name: str, cache_dir: Path) -> FastEmbedEmbedder:
    return FastEmbedEmbedder(model_name, cache_dir)


@lru_cache
def load_reranker(
    model_name: str,
    cache_dir: Path,
    threads: int | None = None,
    max_tokens: int = 512,
    batch_size: int = 32,
) -> FastEmbedReranker:
    return FastEmbedReranker(model_name, cache_dir, threads, max_tokens, batch_size)


def _unavailable(model_name: str, exc: Exception) -> HTTPException:
    logger.error("No se pudo cargar el modelo %s: %s", model_name, exc)
    return HTTPException(
        status.HTTP_503_SERVICE_UNAVAILABLE, UNAVAILABLE_MESSAGE.format(model=model_name)
    )


def get_embedder_loader(
    settings: Annotated[Settings, Depends(get_settings)],
) -> Callable[[], Embedder]:
    """Función que carga el embedder (o responde 503). En las pruebas se reemplaza esta
    dependencia por una que devuelve el embedder falso."""

    def load() -> Embedder:
        try:
            return load_embedder(settings.embeddings_modelo, settings.embeddings_cache_dir)
        except Exception as exc:  # sin internet, caché dañado, modelo no soportado...
            raise _unavailable(settings.embeddings_modelo, exc) from exc

    return load


def get_embedder(
    loader: Annotated[Callable[[], Embedder], Depends(get_embedder_loader)],
) -> Embedder:
    """Para los endpoints que no funcionan sin embeddings (buscar, preguntar, reindexar)."""
    return loader()


def get_reranker(settings: Annotated[Settings, Depends(get_settings)]) -> Callable[[], Reranker]:
    """Devuelve una función que carga el reranker solo si la búsqueda lo usa (`rerank=true`):
    así no se ocupa RAM ni se descarga el modelo si nunca se pide."""

    def load() -> Reranker:
        try:
            return load_reranker(
                settings.reranker_modelo,
                settings.embeddings_cache_dir,
                settings.reranker_hilos,
                settings.reranker_max_tokens,
                settings.reranker_lote,
            )
        except Exception as exc:
            raise _unavailable(settings.reranker_modelo, exc) from exc

    return load


EmbedderDep = Annotated[Embedder, Depends(get_embedder)]
EmbedderLoaderDep = Annotated[Callable[[], Embedder], Depends(get_embedder_loader)]
RerankerDep = Annotated[Callable[[], Reranker], Depends(get_reranker)]
