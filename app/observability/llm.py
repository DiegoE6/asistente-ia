"""Una llamada a Claude, observada: span de OpenTelemetry, costo y fila de bitácora.

Uso en cada lugar que llama a Claude:

    with llm_call(settings, model, "router", prompt_version=ROUTER_PROMPT) as call:
        response = client.messages.create(...)
        uso = call.finish(response.usage, response.stop_reason)

Si la llamada lanza una excepción, el `with` la registra (span con error y fila de bitácora
con el error) y la deja pasar.

El span se crea con `start_span` y NO se vuelve el "span actual": el ciclo de herramientas es
un generador que el stream SSE avanza desde hilos distintos, y activar un span en un hilo y
cerrarlo en otro rompe el contexto de OpenTelemetry. Su padre es el span actual al crearlo
(la petición o el nodo del grafo).
"""

import time
from typing import Any

from anthropic.types import Usage
from opentelemetry.trace import Status, StatusCode

from app.config import Settings
from app.llm.costs import Uso, calculate_usage
from app.observability.bitacora import writer
from app.observability.context import current_request
from app.observability.tracing import trace_id_of, tracer

QUESTION_CHARS = 200


class LlmCall:
    def __init__(
        self,
        settings: Settings,
        model: str,
        operation: str,
        *,
        prompt_version: str | None = None,
        iteration: int | None = None,
    ) -> None:
        self.settings = settings
        self.model = model
        self.operation = operation
        self.prompt_version = prompt_version
        self.iteration = iteration
        self.uso: Uso | None = None
        self.span = tracer().start_span(
            f"claude {operation}",
            attributes={
                # Convenciones GenAI de OpenTelemetry...
                "gen_ai.operation.name": "chat",
                "gen_ai.system": "anthropic",
                "gen_ai.provider.name": "anthropic",
                "gen_ai.request.model": model,
                # ...y los nombres de OpenInference, que son los que dibuja Phoenix.
                "openinference.span.kind": "LLM",
                "llm.model_name": model,
                "llm.provider": "anthropic",
                "app.nodo": operation,
                "app.prompt_version": prompt_version or "",
                "app.iteracion": iteration or 0,
            },
        )
        self._start = time.perf_counter()

    def __enter__(self) -> "LlmCall":
        return self

    def __exit__(self, exc_type, exc, tb) -> None:
        if self.span.is_recording() and self.uso is None:
            if exc is not None:
                self.span.record_exception(exc)
                self.span.set_status(Status(StatusCode.ERROR, type(exc).__name__))
                self._log(None, None, error=f"{type(exc).__name__}: {exc}"[:500])
            self.span.end()

    def finish(self, usage: Usage, stop_reason: str | None) -> Uso:
        uso = calculate_usage(self.settings, self.model, usage, self.operation)
        self.uso = uso
        self.span.set_attributes(
            {
                "gen_ai.usage.input_tokens": uso.tokens_entrada,
                "gen_ai.usage.output_tokens": uso.tokens_salida,
                "gen_ai.usage.cache_creation.input_tokens": uso.tokens_cache_escritura,
                "gen_ai.usage.cache_read.input_tokens": uso.tokens_cache_lectura,
                "gen_ai.response.finish_reasons": [stop_reason or ""],
                "llm.token_count.prompt": uso.tokens_entrada,
                "llm.token_count.completion": uso.tokens_salida,
                "llm.token_count.total": uso.tokens_entrada + uso.tokens_salida,
                "llm.token_count.prompt_details.cache_write": uso.tokens_cache_escritura,
                "llm.token_count.prompt_details.cache_read": uso.tokens_cache_lectura,
                "app.costo_usd": uso.costo_usd,
            }
        )
        self._log(uso, stop_reason)
        self.span.end()
        return uso

    def _log(self, uso: Uso | None, stop_reason: str | None, error: str | None = None) -> None:
        if not self.settings.bitacora_activa:
            return
        request = current_request()
        question = request.pregunta if request else None
        row: dict[str, Any] = {
            "trace_id": request.trace_id if request else trace_id_of(self.span),
            "conversacion_id": request.conversacion_id if request else None,
            "endpoint": request.endpoint if request else "otro",
            "nodo": self.operation,
            "modelo": self.model,
            "prompt_version": self.prompt_version,
            "tokens_entrada": uso.tokens_entrada if uso else 0,
            "tokens_salida": uso.tokens_salida if uso else 0,
            "cache_escritura": uso.tokens_cache_escritura if uso else 0,
            "cache_lectura": uso.tokens_cache_lectura if uso else 0,
            "costo_usd": uso.costo_usd if uso else 0.0,
            "latencia_ms": round((time.perf_counter() - self._start) * 1000),
            "iteracion": self.iteration,
            "stop_reason": stop_reason,
            "error": error,
            "pregunta": (
                question[:QUESTION_CHARS]
                if question and self.settings.bitacora_guardar_pregunta
                else None
            ),
        }
        writer.enqueue(self.settings.database_url, row)


def llm_call(
    settings: Settings,
    model: str,
    operation: str,
    *,
    prompt_version: str | None = None,
    iteration: int | None = None,
) -> LlmCall:
    return LlmCall(settings, model, operation, prompt_version=prompt_version, iteration=iteration)
