"""API keys para integraciones externas.

Formato: `aia_<prefijo>_<secreto>`. El prefijo (8 caracteres hex) sirve para reconocer la key
en listados; el secreto son 32 bytes aleatorios de `secrets` (256 bits).

En la base solo se guarda `sha256(key)`, nunca la key en claro: si alguien lee la tabla, no
puede usar las keys. Basta con SHA-256 (sin bcrypt) porque la key es aleatoria y larga: no hay
diccionario que probar, a diferencia de una contraseña que eligió una persona. Se busca por el
hash con un índice único.

Permisos: `lectura` (GET), `agente` (preguntar: agente, chat, reportes), `webhooks` (recibir
alarmas) y `admin` (escrituras que no son del agente: subir o borrar bases y manuales, OCR,
reindexar, confirmar o descartar órdenes, reintentar entregas).
"""

from __future__ import annotations

import hashlib
import secrets
from datetime import datetime
from typing import Literal
from uuid import UUID

import psycopg
from pydantic import BaseModel

Permiso = Literal["lectura", "agente", "webhooks", "admin"]
PERMISOS: tuple[Permiso, ...] = ("lectura", "agente", "webhooks", "admin")
KEY_PREFIX = "aia_"


class ApiKey(BaseModel):
    id: UUID
    nombre: str
    prefijo: str
    permisos: list[Permiso]
    creada_en: datetime
    ultimo_uso_en: datetime | None
    revocada_en: datetime | None

    @property
    def activa(self) -> bool:
        return self.revocada_en is None


def generate() -> tuple[str, str]:
    """Una key nueva: (key completa, prefijo). La key se muestra una sola vez."""
    prefijo = secrets.token_hex(4)
    return f"{KEY_PREFIX}{prefijo}_{secrets.token_urlsafe(32)}", prefijo


def hash_key(key: str) -> str:
    return hashlib.sha256(key.encode()).hexdigest()


class ApiKeyRepository:
    def __init__(self, conn: psycopg.Connection) -> None:
        self.conn = conn

    def create(self, nombre: str, permisos: list[str]) -> tuple[ApiKey, str]:
        """Crea la key y devuelve (fila, key en claro). La key en claro no se guarda."""
        key, prefijo = generate()
        row = self.conn.execute(
            "insert into api_keys (nombre, prefijo, hash, permisos) values (%s, %s, %s, %s)"
            " returning id, nombre, prefijo, permisos, creada_en, ultimo_uso_en, revocada_en",
            (nombre, prefijo, hash_key(key), list(permisos)),
        ).fetchone()
        return ApiKey(**row), key

    def find(self, key: str) -> ApiKey | None:
        row = self.conn.execute(
            "select id, nombre, prefijo, permisos, creada_en, ultimo_uso_en, revocada_en"
            " from api_keys where hash = %s",
            (hash_key(key),),
        ).fetchone()
        return ApiKey(**row) if row else None

    def touch(self, key_id: UUID) -> None:
        """Último uso, como máximo una escritura por minuto por key (no una por petición)."""
        self.conn.execute(
            "update api_keys set ultimo_uso_en = now() where id = %s"
            " and (ultimo_uso_en is null or ultimo_uso_en < now() - interval '1 minute')",
            (key_id,),
        )

    def list(self) -> list[ApiKey]:
        rows = self.conn.execute(
            "select id, nombre, prefijo, permisos, creada_en, ultimo_uso_en, revocada_en"
            " from api_keys order by creada_en desc"
        ).fetchall()
        return [ApiKey(**row) for row in rows]

    def revoke(self, prefijo: str) -> ApiKey | None:
        row = self.conn.execute(
            "update api_keys set revocada_en = now() where prefijo = %s and revocada_en is null"
            " returning id, nombre, prefijo, permisos, creada_en, ultimo_uso_en, revocada_en",
            (prefijo,),
        ).fetchone()
        return ApiKey(**row) if row else None
