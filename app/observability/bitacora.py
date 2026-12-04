"""Bitácora de llamadas a Claude en Postgres (`bitacora_llm`), sin frenar la respuesta.

Cada llamada deja una fila en una `queue.Queue` (una fila segura entre hilos) y sigue: quien
responde al usuario nunca espera a Postgres. Un hilo "demonio" (vive mientras vive el proceso
y no impide que se cierre) saca las filas y las inserta con su propia conexión. Si Postgres
falla, se registra el error en el log, se descarta la fila y se sigue: la bitácora nunca rompe
una respuesta. Al apagar la app, `flush()` vacía la cola antes de salir.

Las filas llevan la URL de su base: así las evals (que corren contra `asistente_test`) dejan
su bitácora en esa base y no en la de desarrollo.
"""

import logging
import queue
import threading
from typing import Any

import psycopg

logger = logging.getLogger(__name__)

MAX_PENDING = 10_000  # si Postgres no responde por mucho tiempo, no se acumula sin fin
CONNECT_TIMEOUT_S = 3

COLUMNS = (
    "trace_id",
    "conversacion_id",
    "endpoint",
    "nodo",
    "modelo",
    "prompt_version",
    "tokens_entrada",
    "tokens_salida",
    "cache_escritura",
    "cache_lectura",
    "costo_usd",
    "latencia_ms",
    "iteracion",
    "stop_reason",
    "error",
    "pregunta",
)
# Columnas que nunca van nulas: si la fila no las trae, valen 0.
ZERO_DEFAULTS = {
    "tokens_entrada": 0,
    "tokens_salida": 0,
    "cache_escritura": 0,
    "cache_lectura": 0,
    "costo_usd": 0.0,
}
INSERT_SQL = (
    f"insert into bitacora_llm ({', '.join(COLUMNS)}) "
    f"values ({', '.join(f'%({c})s' for c in COLUMNS)})"
)

_STOP = object()


class BitacoraWriter:
    def __init__(self) -> None:
        self._queue: queue.Queue = queue.Queue(maxsize=MAX_PENDING)
        self._thread: threading.Thread | None = None
        self._lock = threading.Lock()

    def enqueue(self, database_url: str, row: dict[str, Any]) -> None:
        self._ensure_thread()
        try:
            values = {c: row.get(c, ZERO_DEFAULTS.get(c)) for c in COLUMNS}
            self._queue.put_nowait((database_url, values))
        except queue.Full:
            logger.warning("Bitácora llena: se descarta una fila (¿Postgres caído?)")

    def _ensure_thread(self) -> None:
        with self._lock:
            if self._thread is None or not self._thread.is_alive():
                self._thread = threading.Thread(target=self._run, name="bitacora", daemon=True)
                self._thread.start()

    def _run(self) -> None:
        connections: dict[str, psycopg.Connection] = {}
        while True:
            item = self._queue.get()
            try:
                if item is _STOP:
                    break
                url, row = item
                self._insert(connections, url, row)
            finally:
                self._queue.task_done()
        for conn in connections.values():
            conn.close()

    @staticmethod
    def _insert(connections: dict[str, psycopg.Connection], url: str, row: dict) -> None:
        try:
            conn = connections.get(url)
            if conn is None or conn.closed:
                conn = psycopg.connect(url, autocommit=True, connect_timeout=CONNECT_TIMEOUT_S)
                connections[url] = conn
            conn.execute(INSERT_SQL, row)
        except Exception as exc:  # la bitácora nunca rompe nada: se registra y se sigue
            logger.error("No se pudo escribir en la bitácora: %s", exc)
            stale = connections.pop(url, None)
            if stale is not None:
                stale.close()

    def flush(self, timeout_s: float = 5.0) -> bool:
        """Escribe lo pendiente y detiene el hilo (al apagar la app). True si alcanzó."""
        with self._lock:
            thread = self._thread
            if thread is None or not thread.is_alive():
                return True
            self._queue.put(_STOP)
            self._thread = None
        thread.join(timeout_s)
        if thread.is_alive():
            logger.warning("La bitácora no terminó de escribir en %.0f s", timeout_s)
            return False
        return True


writer = BitacoraWriter()
