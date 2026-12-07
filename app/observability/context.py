"""Datos de la petición en curso: trace id, endpoint, conversación y pregunta.

Se guardan en una `ContextVar`: una variable "por petición" que no se mezcla entre peticiones
que corren al mismo tiempo. El middleware crea un `RequestInfo` al llegar la petición y los
endpoints lo completan (conversación, pregunta). Es un objeto mutable a propósito: el stream
SSE corre en hilos con una COPIA del contexto, y una copia ve el mismo objeto, así que lo que
el endpoint le agrega después también lo ve la bitácora.
"""

from contextvars import ContextVar, Token
from dataclasses import dataclass

# Prefijo de la ruta -> nombre del endpoint en la bitácora (el primero que coincida).
ENDPOINTS = (
    ("/v1/agente", "v1"),
    ("/v2/agente", "v2"),
    ("/v1/chat", "chat"),
    ("/v1/manuales/preguntar", "preguntar"),
    ("/v1/reportes", "reporte"),
    ("/v1/webhooks/alarmas", "alarma"),  # fase 10: diagnóstico automático de una alarma
)


@dataclass
class RequestInfo:
    trace_id: str
    endpoint: str
    conversacion_id: str | None = None
    pregunta: str | None = None


_request: ContextVar[RequestInfo | None] = ContextVar("peticion", default=None)


def endpoint_name(path: str) -> str:
    if path.startswith("/v1/manuales/") and path.endswith("/ocr"):
        return "ocr"
    for prefix, name in ENDPOINTS:
        if path.startswith(prefix):
            return name
    return "otro"


def start_request(trace_id: str, path: str) -> Token:
    return _request.set(RequestInfo(trace_id=trace_id, endpoint=endpoint_name(path)))


def end_request(token: Token) -> None:
    _request.reset(token)


def current_request() -> RequestInfo | None:
    return _request.get()


def annotate(*, conversacion_id: object = None, pregunta: str | None = None) -> None:
    """Agrega la conversación y la pregunta a la petición en curso (si hay una)."""
    info = _request.get()
    if info is None:
        return
    if conversacion_id is not None:
        info.conversacion_id = str(conversacion_id)
    if pregunta is not None:
        info.pregunta = pregunta


def current_trace_id() -> str | None:
    info = _request.get()
    return info.trace_id if info else None
