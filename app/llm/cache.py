"""Prompt caching (fase 8): marca el system prompt para que Anthropic lo guarde en caché.

Con `cache_control` el prefijo de la petición (herramientas + system) se guarda 5 minutos; las
preguntas siguientes lo leen a 0.10x del precio de entrada en Haiku (0.05x en Sonnet) y
escribirlo cuesta 1.25x una vez. Si el prefijo no llega al mínimo cacheable (512 tokens en
Haiku y Sonnet 5.5), Anthropic simplemente no lo guarda: no hay error ni costo extra.
"""

from typing import Any

from app.config import Settings


def cached_system(settings: Settings, text: str) -> str | list[dict[str, Any]]:
    """El system como bloque con `cache_control` si el caching está activo; si no, el texto."""
    if not settings.prompt_cache:
        return text
    return [{"type": "text", "text": text, "cache_control": {"type": "ephemeral"}}]
