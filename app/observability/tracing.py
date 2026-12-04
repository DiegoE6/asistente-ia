"""Trazas con OpenTelemetry.

Un *span* es una operación con inicio, fin y atributos ("llamada a Claude: 1.2 s, 3,000
tokens"). Una *traza* es el árbol de spans de una misma petición, unidos por el trace id: dice
qué llamó a qué y dónde se fue el tiempo.

Siempre hay un `TracerProvider` (así cada petición tiene trace id aunque no haya visor). Las
trazas solo salen de la app si `OTEL_EXPORTER_OTLP_ENDPOINT` tiene valor (el visor Phoenix del
perfil `obs`); si el visor no está levantado, el exportador falla en segundo plano y la app
sigue igual. Nada se manda a servicios externos.
"""

import logging

from opentelemetry import trace
from opentelemetry.sdk.resources import Resource
from opentelemetry.sdk.trace import TracerProvider
from opentelemetry.sdk.trace.export import BatchSpanProcessor

from app.config import Settings

logger = logging.getLogger(__name__)

TRACER_NAME = "asistente-ia"
MAX_ATTRIBUTE_CHARS = 2000  # SQL, entradas de herramientas: recortadas

_provider: TracerProvider | None = None


def setup_tracing(settings: Settings) -> TracerProvider:
    """Configura el proveedor global una sola vez (OpenTelemetry no deja reemplazarlo)."""
    global _provider
    if _provider is not None:
        return _provider
    resource = Resource.create(
        {
            "service.name": settings.otel_service_name,
            # Phoenix agrupa las trazas por proyecto con este atributo (si no, "default").
            "openinference.project.name": settings.otel_service_name,
        }
    )
    provider = TracerProvider(resource=resource)
    endpoint = settings.otel_exporter_otlp_endpoint.rstrip("/")
    if endpoint:
        # Import aquí: sin visor no hace falta cargar el exportador.
        from opentelemetry.exporter.otlp.proto.http.trace_exporter import OTLPSpanExporter

        provider.add_span_processor(
            BatchSpanProcessor(OTLPSpanExporter(endpoint=f"{endpoint}/v1/traces", timeout=3))
        )
        logger.info("Trazas OpenTelemetry hacia %s", endpoint)
    trace.set_tracer_provider(provider)
    _provider = provider
    return provider


def tracer() -> trace.Tracer:
    return trace.get_tracer(TRACER_NAME)


def trace_id_of(span: trace.Span) -> str | None:
    context = span.get_span_context()
    if not context.is_valid:
        return None
    return format(context.trace_id, "032x")


def shorten(value: object) -> str:
    text = str(value)
    return text if len(text) <= MAX_ATTRIBUTE_CHARS else text[:MAX_ATTRIBUTE_CHARS] + "…"


def shutdown_tracing() -> None:
    """Manda las trazas pendientes antes de salir."""
    if _provider is not None:
        _provider.force_flush(timeout_millis=3000)
