"""Configuración de la app leída de variables de entorno o del archivo .env.

pydantic-settings convierte cada variable de entorno en un atributo con tipo:
si DATABASE_URL falta o tiene un tipo incorrecto, la app falla al arrancar con un
mensaje claro en lugar de fallar a la mitad de una petición.
"""

from functools import lru_cache
from pathlib import Path
from typing import Literal

from pydantic import SecretStr, field_validator
from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_file=".env", env_file_encoding="utf-8", extra="ignore")

    app_name: str = "asistente-ia"
    database_url: str = "postgresql://asistente:asistente@localhost:5432/asistente"
    data_dir: Path = Path("data")

    # Tamaño máximo de cualquier archivo subido (bases y manuales), en megabytes.
    max_upload_mb: int = 50

    # SecretStr evita que la llave aparezca en logs o errores.
    anthropic_api_key: SecretStr | None = None
    anthropic_model: str = "claude-haiku-5-5"
    anthropic_timeout_s: float = 60.0
    anthropic_max_retries: int = 2
    # Cuánto razona el modelo antes de responder: low | medium | high | xhigh | max.
    # Más esfuerzo = más tokens de salida (se cobran) y más espera.
    anthropic_effort: str = "low"

    # Precios en USD por millón de tokens: {modelo: [entrada, salida]}. También es la lista
    # de modelos permitidos: pedir uno que no esté aquí responde 422.
    precios_modelos: dict[str, tuple[float, float]] = {
        "claude-haiku-5-5": (0.10, 0.50),
        "claude-sonnet-5-5": (2.00, 10.00),
    }

    # Límites para no gastar de más.
    chat_max_mensajes: int = 20
    chat_max_caracteres: int = 4000  # por mensaje
    chat_max_tokens: int = 8000
    reporte_max_caracteres: int = 4000
    reporte_max_tokens: int = 2000
    ocr_max_paginas: int = 5
    ocr_max_tokens: int = 4000

    # RAG sobre los manuales (fase 3). Los modelos corren local con fastembed y se descargan
    # la primera vez a embeddings_cache_dir (fuera de git).
    embeddings_cache_dir: Path = Path(".cache/modelos")
    # Cambiar a un modelo de otra dimensión requiere una migración (columna vector(768)).
    embeddings_modelo: str = "jinaai/jina-embeddings-v2-base-es"
    reranker_modelo: str = "BAAI/bge-reranker-v2-m3-int8"
    # Defaults elegidos con scripts/evaluar_busqueda.py (ver docs/fase-3-rag-manuales.md).
    rag_top_k: int = 5  # fragmentos finales (los que recibe Claude)
    rag_candidatos: int = 20  # cuántos trae cada búsqueda antes de fusionar y reordenar
    rag_modo: Literal["vector", "texto", "hibrido"] = "hibrido"
    # El rerank mejora el orden (MRR 0.79 -> 0.91) pero no el recall@5, y en CPU tarda ~1 s
    # por candidato: queda apagado por defecto y se puede pedir por petición.
    rag_rerank: bool = False
    # Si el mejor fragmento queda debajo del umbral, no se llama a Claude. Con rerank se compara
    # la sigmoide del logit del reranker (0 a 1); sin rerank, la similitud coseno.
    rag_umbral: float = 0.00025
    rag_umbral_vector: float = 0.30
    # Agente con herramientas (fase 4).
    agente_max_iteraciones: int = 8  # llamadas a Claude por pregunta
    agente_presupuesto_usd: float = 0.02  # por pregunta; si se pasa, el agente se detiene
    agente_max_caracteres: int = 2000  # del mensaje del usuario
    agente_max_tokens: int = 4000  # por llamada
    agente_memoria_tokens: int = 30000  # historial estimado; arriba se recortan turnos viejos
    # Consultas del agente al historial de la planta (solo lectura).
    sql_max_filas: int = 200
    sql_tiempo_max_s: float = 3.0
    sql_max_resultado_caracteres: int = 12000
    sql_max_intentos_fallidos: int = 2  # por pregunta
    sql_max_bytes: int = 1_000_000  # tamaño máximo de una cadena o blob dentro de SQLite
    # Riesgo de falla (fase 12): tiempo máximo de una predicción (la primera carga el modelo).
    riesgo_tiempo_max_s: float = 5.0

    # Grafo multi-agente (fase 5, /v2/agente).
    grafo_presupuesto_usd: float = 0.02  # por pregunta, sumando todos los nodos
    grafo_iter_manual: int = 3
    grafo_iter_historial: int = 5
    grafo_iter_ordenes: int = 3
    grafo_memoria_turnos: int = 3  # turnos anteriores que ven el router y la síntesis
    grafo_router_max_tokens: int = 1500

    rag_max_caracteres: int = 1000  # de la pregunta
    rag_max_tokens: int = 2000

    # Observabilidad y costo (fase 8).
    # Lectura de caché como fracción del precio de entrada (la escritura de 5 min cuesta 1.25x).
    cache_lectura_factor: dict[str, float] = {
        "claude-haiku-5-5": 0.10,
        "claude-sonnet-5-5": 0.05,
    }
    prompt_cache: bool = True  # cache_control en el ciclo de herramientas, router y síntesis
    # Bitácora de llamadas a Claude en Postgres (tabla bitacora_llm).
    bitacora_activa: bool = True
    # Privacidad: guarda los primeros 200 caracteres de la pregunta para el panel de Métricas.
    # Con false la bitácora solo guarda números (tokens, costo, latencia), nunca texto.
    bitacora_guardar_pregunta: bool = True
    retencion_bitacora_dias: int = 90
    retencion_checkpoints_dias: int = 30
    # Trazas OpenTelemetry. Vacío = no se exportan (la app funciona igual). Con el visor del
    # perfil obs: http://localhost:6006 (Phoenix recibe OTLP por HTTP en /v1/traces).
    otel_exporter_otlp_endpoint: str = ""
    otel_service_name: str = "asistente-ia"
    # Fase 11: "texto" (legible, en local) o "json" (una línea JSON con trace_id, en producción).
    log_formato: Literal["texto", "json"] = "texto"
    # Routing en v1 (apagado hasta medir): si un turno usa manual e historial, las iteraciones
    # que faltan (incluida la respuesta final) van con routing_modelo.
    routing_mixtas: bool = False
    routing_modelo: str = "claude-sonnet-5-5"
    routing_presupuesto_usd: float = 0.06  # por pregunta cuando se escala
    # Reranker: hilos de onnxruntime (None = los que elija), longitud máxima en tokens y lote.
    reranker_hilos: int | None = None
    reranker_max_tokens: int = 512
    reranker_lote: int = 32

    # Servidor MCP (fase 9). La base que consultan sus herramientas: vacío = planta de ejemplo.
    mcp_fuente_id: str = ""
    # El proceso stdio no carga el modelo de embeddings (~700 MB): le pide la búsqueda a la API.
    mcp_api_url: str = "http://127.0.0.1:8000"
    mcp_max_caracteres: int = 12000  # por respuesta (el cliente paga los tokens)
    mcp_pagina_max_caracteres: int = 6000  # texto de una página de manual
    # Transporte HTTP opcional en /mcp de la API: sin token no se monta.
    mcp_token: SecretStr | None = None
    # Fase 10: si la API exige keys, el proceso stdio manda esta en X-API-Key (permiso lectura).
    mcp_api_key: SecretStr | None = None

    # Integraciones (fase 10).
    # Webhook entrante de alarmas: secreto compartido con el SCADA (HMAC-SHA256). Sin él, el
    # endpoint responde 503: nunca se acepta un evento sin firma.
    webhook_secreto_entrante: SecretStr | None = None
    webhook_tolerancia_s: int = 300  # ventana del timestamp firmado (reenvíos)
    webhook_max_bytes: int = 8192  # tamaño máximo del cuerpo
    # Base de historial contra la que se validan y diagnostican las alarmas: vacío = ejemplo.
    webhook_fuente_id: str = ""
    # Anti-ruido: un borrador abierto del mismo equipo y alarma agrupa los eventos nuevos.
    alarma_agrupar_horas: float = 4.0
    alarma_presupuesto_usd: float = 0.02  # por evento
    alarma_max_eventos_ia_dia: int = 50  # con diagnóstico de IA, por día (hora de la planta)
    alarma_diagnostico_max_caracteres: int = 2000  # del texto del agente en la justificación
    planta_zona_horaria: str = "America/Monterrey"
    integraciones_sondeo_s: float = 30.0  # cada cuánto revisa el hilo si hay trabajo
    # Fase 11: al apagar, cuánto se espera al evento que se está diagnosticando. Si no termina,
    # al arrancar de nuevo queda en `error` (mark_interrupted). Menor que el stop_grace_period.
    integraciones_apagado_s: float = 20.0
    # Webhook saliente: vacío = no se manda nada.
    webhook_salida_url: str = ""
    webhook_secreto_salida: SecretStr | None = None
    webhook_salida_formato: Literal["json", "slack"] = "json"
    webhook_salida_max_intentos: int = 5
    webhook_salida_timeout_s: float = 5.0
    # Liga a la bandeja que va en la notificación.
    web_url: str = "http://localhost:3000"

    # API keys y rate limiting (fase 10).
    requiere_api_key: bool = False
    limite_agente_por_min: float = 10.0
    limite_agente_rafaga: int = 3
    limite_webhooks_por_min: float = 60.0
    limite_webhooks_rafaga: int = 10

    @field_validator(
        "anthropic_api_key",
        "mcp_token",
        "mcp_api_key",
        "webhook_secreto_entrante",
        "webhook_secreto_salida",
        mode="before",
    )
    @classmethod
    def empty_key_is_missing(cls, value: object) -> object:
        """Una variable secreta vacía en .env (`ANTHROPIC_API_KEY=`) cuenta como no configurada."""
        if isinstance(value, str) and not value.strip():
            return None
        return value

    @property
    def ia_configurada(self) -> bool:
        return self.anthropic_api_key is not None


@lru_cache
def get_settings() -> Settings:
    """Devuelve una sola instancia de Settings para toda la app (se lee .env una vez)."""
    return Settings()
