"""Rate limiting con GCRA (Generic Cell Rate Algorithm), guardado en Postgres.

GCRA es un token bucket que guarda UN solo dato por cliente: el TAT ("theoretical arrival
time"), la hora en que su cubeta quedaría vacía. Con un límite de `r` peticiones por minuto,
cada petición "cuesta" `T = 60/r` segundos y la ráfaga permite `b` peticiones seguidas:

    tolerancia = T * (b - 1)
    se acepta si   max(TAT, ahora) - ahora <= tolerancia
    y entonces     TAT = max(TAT, ahora) + T
    si no:         Retry-After = max(TAT, ahora) - tolerancia - ahora   (segundos)

Frente a una ventana fija ("10 por minuto"), no deja pasar el doble justo en el cambio de
minuto; frente a una ventana deslizante con log, no guarda una fila por petición.

En Postgres es UN solo `INSERT ... ON CONFLICT DO UPDATE ... WHERE ... RETURNING`: atómico,
sin condiciones de carrera entre procesos. Si no regresa fila, la petición se rechaza.
Si Postgres falla, se deja pasar (fail-open) y se registra en el log: el rate limit no debe
tumbar la API.
"""

import logging
import math
from dataclasses import dataclass
from datetime import datetime, timedelta

import psycopg

logger = logging.getLogger(__name__)


@dataclass(frozen=True)
class Limit:
    por_minuto: float
    rafaga: int

    @property
    def intervalo_s(self) -> float:
        return 60.0 / self.por_minuto

    @property
    def tolerancia_s(self) -> float:
        return self.intervalo_s * (max(self.rafaga, 1) - 1)


@dataclass(frozen=True)
class Decision:
    permitido: bool
    retry_after_s: int = 0


def gcra(tat: datetime | None, now: datetime, limit: Limit) -> tuple[Decision, datetime | None]:
    """El algoritmo en Python puro: (decisión, nuevo TAT o None si no cambia)."""
    base = max(tat, now) if tat is not None else now
    if (base - now).total_seconds() > limit.tolerancia_s:
        wait = (base - now).total_seconds() - limit.tolerancia_s
        return Decision(False, max(1, math.ceil(wait))), None
    return Decision(True), base + timedelta(seconds=limit.intervalo_s)


class MemoryRateLimiter:
    """Para las pruebas (y como referencia): el mismo algoritmo con un dict."""

    def __init__(self) -> None:
        self.tats: dict[str, datetime] = {}

    def check(self, clave: str, limit: Limit, now: datetime) -> Decision:
        decision, new_tat = gcra(self.tats.get(clave), now, limit)
        if new_tat is not None:
            self.tats[clave] = new_tat
        return decision


class AllowAllRateLimiter:
    """No limita (pruebas que no tratan del rate limit)."""

    def check(self, clave: str, limit: Limit, now: datetime) -> Decision:
        return Decision(True)


UPSERT_SQL = """
insert into limites_tasa (clave, tat)
values (%(clave)s, %(now)s + make_interval(secs => %(t)s))
on conflict (clave) do update
    set tat = greatest(limites_tasa.tat, %(now)s) + make_interval(secs => %(t)s)
    where greatest(limites_tasa.tat, %(now)s) - %(now)s <= make_interval(secs => %(tau)s)
returning tat
"""


class PostgresRateLimiter:
    def __init__(self, database_url: str) -> None:
        self.database_url = database_url

    def check(self, clave: str, limit: Limit, now: datetime) -> Decision:
        params = {"clave": clave, "now": now, "t": limit.intervalo_s, "tau": limit.tolerancia_s}
        try:
            with psycopg.connect(self.database_url, autocommit=True, connect_timeout=2) as conn:
                if conn.execute(UPSERT_SQL, params).fetchone() is not None:
                    return Decision(True)
                row = conn.execute(
                    "select tat from limites_tasa where clave = %s", (clave,)
                ).fetchone()
        except psycopg.Error as exc:
            logger.error("Rate limit sin Postgres (se deja pasar): %s", exc)
            return Decision(True)
        decision, _ = gcra(row[0] if row else None, now, limit)
        return decision if not decision.permitido else Decision(False, 1)
