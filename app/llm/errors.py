"""Traduce los errores de la API de Anthropic a respuestas en español.

| Error de Anthropic          | Respondemos | Por qué                                      |
|-----------------------------|-------------|----------------------------------------------|
| 401 / 403 clave inválida    | 503         | Es un problema de configuración del servidor |
| 402 sin créditos            | 503         | Igual: el servicio no está disponible        |
| 429 límite de uso           | 429         | El cliente puede reintentar más tarde        |
| 529 / 5xx saturado          | 503         | Anthropic no está disponible por ahora       |
| tiempo agotado              | 504         |                                              |
| sin conexión                | 502         |                                              |
| 400 petición inválida       | 502         | Sería un error nuestro al armar la petición  |
| Claude se niega a responder | 422         | `stop_reason == "refusal"`                   |
"""

import logging
from dataclasses import dataclass, replace

import anthropic
from fastapi import HTTPException

logger = logging.getLogger(__name__)


@dataclass
class LLMError(Exception):
    status_code: int
    codigo: str
    mensaje: str

    def to_http(self) -> HTTPException:
        return HTTPException(self.status_code, self.mensaje)


INVALID_KEY = LLMError(
    503, "clave_invalida", "La clave de Anthropic no es válida o no tiene permisos. Revisa .env."
)
NO_CREDITS = LLMError(503, "sin_creditos", "La cuenta de Anthropic no tiene créditos.")
RATE_LIMIT = LLMError(
    429, "limite_de_uso", "Se alcanzó el límite de uso de Anthropic. Intenta en unos minutos."
)
OVERLOADED = LLMError(
    503, "saturado", "Claude está saturado o no disponible. Intenta en unos minutos."
)
TIMEOUT = LLMError(504, "tiempo_agotado", "Claude tardó demasiado en responder.")
CONNECTION = LLMError(502, "sin_conexion", "No se pudo conectar con la API de Anthropic.")
BAD_REQUEST = LLMError(502, "peticion_invalida", "La petición a Claude fue rechazada.")
UNKNOWN = LLMError(502, "error_api", "Error inesperado de la API de Anthropic.")
REFUSAL = LLMError(422, "rechazo", "Claude no quiso responder esta solicitud.")

# Un error que llega a la mitad de un stream trae status 200: se clasifica por su tipo.
_BY_TYPE = {
    "authentication_error": INVALID_KEY,
    "permission_error": INVALID_KEY,
    "billing_error": NO_CREDITS,
    "rate_limit_error": RATE_LIMIT,
    "overloaded_error": OVERLOADED,
    "api_error": OVERLOADED,
    "timeout_error": TIMEOUT,
    "invalid_request_error": BAD_REQUEST,
}


def translate(exc: anthropic.AnthropicError) -> LLMError:
    """Elige el error en español. El orden importa: las clases más específicas primero."""
    match exc:
        case anthropic.AuthenticationError() | anthropic.PermissionDeniedError():
            error = INVALID_KEY
        case anthropic.PaymentRequiredError():
            error = NO_CREDITS
        case anthropic.RateLimitError():
            error = RATE_LIMIT
        case anthropic.GatewayTimeoutError() | anthropic.DeadlineExceededError():
            error = TIMEOUT
        case anthropic.InternalServerError():  # 529, 503 y demás 5xx
            error = OVERLOADED
        case anthropic.BadRequestError():
            error = BAD_REQUEST
        case anthropic.APIStatusError():
            error = _BY_TYPE.get(exc.type or "", UNKNOWN)
        case anthropic.APITimeoutError():  # subclase de APIConnectionError: va antes
            error = TIMEOUT
        case anthropic.APIConnectionError():
            error = CONNECTION
        case _:
            error = UNKNOWN
    # Nunca se registra el contenido de la conversación ni la clave; solo qué falló.
    logger.warning(
        "Error de la API de Anthropic: %s (%s) -> %s",
        type(exc).__name__,
        getattr(exc, "status_code", "-"),
        error.codigo,
    )
    return replace(error)  # una copia: las constantes no se lanzan ni se modifican
