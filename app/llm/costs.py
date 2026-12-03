"""Tokens y costo en USD de cada llamada a Claude."""

import logging

from anthropic.types import Usage
from pydantic import BaseModel

from app.config import Settings

logger = logging.getLogger(__name__)

# Multiplicadores sobre el precio de entrada para tokens de caché (por si se usa más adelante).
CACHE_WRITE_FACTOR = 1.25
CACHE_READ_FACTOR = 0.10


class Uso(BaseModel):
    modelo: str
    tokens_entrada: int
    tokens_salida: int
    costo_usd: float


def calculate_usage(settings: Settings, model: str, usage: Usage, operation: str) -> Uso:
    """Convierte el `usage` de la respuesta en tokens y costo, y lo registra en el log.

    Los tokens de razonamiento (thinking) vienen dentro de `output_tokens` y se cobran
    como salida.
    """
    price_in, price_out = settings.precios_modelos[model]
    cache_write = usage.cache_creation_input_tokens or 0
    cache_read = usage.cache_read_input_tokens or 0
    tokens_in = usage.input_tokens + cache_write + cache_read
    cost = (
        usage.input_tokens * price_in
        + cache_write * price_in * CACHE_WRITE_FACTOR
        + cache_read * price_in * CACHE_READ_FACTOR
        + usage.output_tokens * price_out
    ) / 1_000_000
    result = Uso(
        modelo=model,
        tokens_entrada=tokens_in,
        tokens_salida=usage.output_tokens,
        costo_usd=round(cost, 6),
    )
    logger.info(
        "Uso de Claude [%s] modelo=%s entrada=%d salida=%d costo_usd=%.6f",
        operation,
        model,
        result.tokens_entrada,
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
    )
