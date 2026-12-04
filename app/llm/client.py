"""El único lugar que crea el cliente de Anthropic.

Reintentos del SDK: ante errores de conexión, timeouts, 408, 409, 429 y 5xx (incluido el
529 "saturado"), el SDK vuelve a intentar solo (`max_retries`, por defecto 2) esperando cada
vez más y respetando el encabezado `retry-after`. Por eso no escribimos un ciclo de reintentos
propio. Un error que llega a la MITAD de un stream ya no se reintenta: lo manejamos nosotros.
"""

from functools import lru_cache
from typing import Annotated

import anthropic
from fastapi import Depends, HTTPException, status

from app.config import Settings, get_settings

NO_KEY_MESSAGE = (
    "La IA no está configurada: falta ANTHROPIC_API_KEY en el archivo .env. "
    "El resto de la app sigue funcionando."
)


@lru_cache
def _build_client(api_key: str, timeout: float, max_retries: int) -> anthropic.Anthropic:
    """Un cliente por configuración: reutiliza conexiones HTTP entre peticiones.

    El SDK trae su propio span de OpenTelemetry por llamada y manda el trace context
    (`traceparent`) a Anthropic. Se apagan los dos: el span `claude <nodo>` de
    `app/observability/llm.py` ya lleva los mismos tokens más costo, nodo y versión del prompt
    (con ambos, el visor contaría cada llamada dos veces), y a Anthropic no le hace falta
    conocer nuestras trazas.
    """
    return anthropic.Anthropic(
        api_key=api_key,
        timeout=timeout,
        max_retries=max_retries,
        open_telemetry={"traces": {"enabled": False}, "propagation": False},
    )


def get_llm_client(settings: Annotated[Settings, Depends(get_settings)]) -> anthropic.Anthropic:
    """Dependencia de FastAPI. Sin clave responde 503; en las pruebas se reemplaza por un fake."""
    if settings.anthropic_api_key is None:
        raise HTTPException(status.HTTP_503_SERVICE_UNAVAILABLE, NO_KEY_MESSAGE)
    return _build_client(
        settings.anthropic_api_key.get_secret_value(),
        settings.anthropic_timeout_s,
        settings.anthropic_max_retries,
    )


def resolve_model(settings: Settings, requested: str | None) -> str:
    """El modelo pedido, o el de por defecto. Solo se aceptan los que tienen precio en Settings."""
    model = requested or settings.anthropic_model
    if model not in settings.precios_modelos:
        allowed = ", ".join(sorted(settings.precios_modelos))
        raise HTTPException(
            status.HTTP_422_UNPROCESSABLE_CONTENT,
            f"Modelo no permitido: {model}. Usa uno de: {allowed}.",
        )
    return model


LLMClientDep = Annotated[anthropic.Anthropic, Depends(get_llm_client)]
