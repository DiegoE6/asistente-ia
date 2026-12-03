"""Configuración de la app leída de variables de entorno o del archivo .env.

pydantic-settings convierte cada variable de entorno en un atributo con tipo:
si DATABASE_URL falta o tiene un tipo incorrecto, la app falla al arrancar con un
mensaje claro en lugar de fallar a la mitad de una petición.
"""

from functools import lru_cache
from pathlib import Path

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

    @field_validator("anthropic_api_key", mode="before")
    @classmethod
    def empty_key_is_missing(cls, value: object) -> object:
        """`ANTHROPIC_API_KEY=` (vacía en .env) cuenta como clave no configurada."""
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
