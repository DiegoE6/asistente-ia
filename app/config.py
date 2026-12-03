"""Configuración de la app leída de variables de entorno o del archivo .env.

pydantic-settings convierte cada variable de entorno en un atributo con tipo:
si DATABASE_URL falta o tiene un tipo incorrecto, la app falla al arrancar con un
mensaje claro en lugar de fallar a la mitad de una petición.
"""

from functools import lru_cache
from pathlib import Path

from pydantic import SecretStr
from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_file=".env", env_file_encoding="utf-8", extra="ignore")

    app_name: str = "asistente-ia"
    database_url: str = "postgresql://asistente:asistente@localhost:5432/asistente"
    data_dir: Path = Path("data")

    # Tamaño máximo de cualquier archivo subido (bases y manuales), en megabytes.
    max_upload_mb: int = 50

    # Se usa a partir de la fase 2. SecretStr evita que la llave aparezca en logs o errores.
    anthropic_api_key: SecretStr | None = None
    anthropic_model: str = "claude-haiku-5-5"


@lru_cache
def get_settings() -> Settings:
    """Devuelve una sola instancia de Settings para toda la app (se lee .env una vez)."""
    return Settings()
