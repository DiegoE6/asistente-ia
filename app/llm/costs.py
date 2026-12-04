"""Tokens y costo en USD de cada llamada a Claude."""

import logging

from anthropic.types import Usage
from pydantic import BaseModel

from app.config import Settings

logger = logging.getLogger(__name__)

# Multiplicadores sobre el precio de entrada para tokens de caché. La escritura (TTL de 5 min)
# cuesta 1.25x en todos los modelos; la lectura depende del modelo (Settings.cache_lectura_factor:
# 0.10x en Haiku 5.5 y 0.05x en Sonnet 5.5).
CACHE_WRITE_FACTOR = 1.25
DEFAULT_CACHE_READ_FACTOR = 0.10


class Uso(BaseModel):
    modelo: str
    tokens_entrada: int  # todos los de entrada, incluidos los de caché
    tokens_salida: int
    costo_usd: float
    tokens_cache_escritura: int = 0
    tokens_cache_lectura: int = 0


def calculate_usage(settings: Settings, model: str, usage: Usage, operation: str) -> Uso:
    """Convierte el `usage` de la respuesta en tokens y costo, y lo registra en el log.

    Los tokens de razonamiento (thinking) vienen dentro de `output_tokens` y se cobran
    como salida.
    """
    price_in, price_out = settings.precios_modelos[model]
    cache_write = usage.cache_creation_input_tokens or 0
    cache_read = usage.cache_read_input_tokens or 0
    tokens_in = usage.input_tokens + cache_write + cache_read
    read_factor = settings.cache_lectura_factor.get(model, DEFAULT_CACHE_READ_FACTOR)
    cost = (
        usage.input_tokens * price_in
        + cache_write * price_in * CACHE_WRITE_FACTOR
        + cache_read * price_in * read_factor
        + usage.output_tokens * price_out
    ) / 1_000_000
    result = Uso(
        modelo=model,
        tokens_entrada=tokens_in,
        tokens_salida=usage.output_tokens,
        costo_usd=round(cost, 6),
        tokens_cache_escritura=cache_write,
        tokens_cache_lectura=cache_read,
    )
    logger.info(
        "Uso de Claude [%s] modelo=%s entrada=%d (caché: escritura=%d lectura=%d) salida=%d "
        "costo_usd=%.6f",
        operation,
        model,
        result.tokens_entrada,
        cache_write,
        cache_read,
        result.tokens_salida,
        result.costo_usd,
    )
    return result


def add_usage(model: str, usages: list[Uso]) -> Uso:
    """Suma varios usos (por ejemplo, un reintento o varias páginas de OCR)."""
    return Uso(
        modelo=model,
        tokens_entrada=sum(u.tokens_entrada for u in usages),
        tokens_salida=sum(u.tokens_salida for u in usages),
        costo_usd=round(sum(u.costo_usd for u in usages), 6),
        tokens_cache_escritura=sum(u.tokens_cache_escritura for u in usages),
        tokens_cache_lectura=sum(u.tokens_cache_lectura for u in usages),
    )
