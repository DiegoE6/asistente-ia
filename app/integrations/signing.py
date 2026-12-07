"""Firma HMAC-SHA256 de webhooks (entrantes y salientes), al estilo de Stripe.

Header: `X-Firma: t=<unix>,v1=<hex>`, donde `v1 = HMAC-SHA256(secreto, f"{t}." + cuerpo)`.

- Se firma el cuerpo CRUDO (los bytes tal como llegan): si se volviera a serializar el JSON,
  cambiarían espacios u orden de llaves y la firma ya no coincidiría.
- El timestamp va dentro de lo firmado: no se puede cambiar sin romper la firma. Con él se
  rechazan los reenvíos de un mensaje viejo (ventana de 5 minutos); dentro de la ventana, un
  reenvío lo detiene la idempotencia por `evento_id`.
- `hmac.compare_digest` compara en tiempo constante: tarda lo mismo si el primer byte está mal
  que si está mal el último, así un atacante no puede adivinar la firma midiendo tiempos.

Este módulo no depende de FastAPI: lo usan también `scripts/simular_alarma.py` y
`scripts/receptor_webhook.py`.
"""

import hashlib
import hmac
import re
import time

SIGNATURE_HEADER = "X-Firma"
_HEADER_RE = re.compile(r"^t=(\d{1,12}),v1=([0-9a-f]{64})$")


class SignatureError(Exception):
    """La firma falta, está mal formada, no coincide o el timestamp está fuera de la ventana.
    El mensaje es para el log; al cliente se le responde un 401 genérico."""


def compute(secret: str, timestamp: int, body: bytes) -> str:
    message = f"{timestamp}.".encode() + body
    return hmac.new(secret.encode(), message, hashlib.sha256).hexdigest()


def sign(secret: str, body: bytes, timestamp: int | None = None) -> str:
    """El valor del header `X-Firma` para `body`."""
    ts = int(time.time()) if timestamp is None else timestamp
    return f"t={ts},v1={compute(secret, ts, body)}"


def verify(
    secret: str,
    header: str | None,
    body: bytes,
    *,
    tolerance_s: int = 300,
    now: float | None = None,
) -> int:
    """Revisa la firma y la ventana de tiempo. Devuelve el timestamp firmado o lanza
    `SignatureError`."""
    if not header:
        raise SignatureError("falta el header de firma")
    match = _HEADER_RE.match(header.strip())
    if match is None:
        raise SignatureError("header de firma mal formado")
    timestamp, received = int(match.group(1)), match.group(2)
    expected = compute(secret, timestamp, body)
    if not hmac.compare_digest(expected, received):
        raise SignatureError("la firma no coincide")
    current = time.time() if now is None else now
    if abs(current - timestamp) > tolerance_s:
        raise SignatureError("timestamp fuera de la ventana")
    return timestamp
