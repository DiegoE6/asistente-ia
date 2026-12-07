"""Formato de los logs de la app: texto legible en local o JSON en producción (LOG_FORMATO).

En JSON cada línea es un objeto con la hora, el nivel, el logger, el mensaje y, si el log
sucede dentro de una petición (o de un evento de alarma), su `trace_id` y `endpoint`: el mismo
trace id del header X-Trace-Id, de la bitácora y de Phoenix. Así un `grep <trace_id>` sobre los
logs del contenedor junta todo lo que pasó en esa petición.
"""

import json
import logging
from datetime import UTC, datetime

from app.observability.context import current_request

TEXT_FORMAT = "%(levelname)-9s %(name)s: %(message)s"


class JsonFormatter(logging.Formatter):
    """Convierte cada registro de `logging` en una línea JSON (solo biblioteca estándar)."""

    def format(self, record: logging.LogRecord) -> str:
        data: dict[str, object] = {
            "ts": datetime.fromtimestamp(record.created, UTC).isoformat(timespec="milliseconds"),
            "nivel": record.levelname,
            "logger": record.name,
            "mensaje": record.getMessage(),
        }
        info = current_request()
        if info is not None:
            data["trace_id"] = info.trace_id
            data["endpoint"] = info.endpoint
        if record.exc_info:
            data["error"] = self.formatException(record.exc_info)
        # ensure_ascii=False: los acentos quedan legibles en vez de á.
        return json.dumps(data, ensure_ascii=False, default=str)


def make_formatter(formato: str) -> logging.Formatter:
    return JsonFormatter() if formato == "json" else logging.Formatter(TEXT_FORMAT)


def configure_logging(formato: str = "texto") -> None:
    """Muestra en consola los logs INFO de la app (`app.*`): migraciones, avance del indexado,
    costo de cada llamada a Claude. Sin esto Python solo muestra WARNING en adelante.

    En JSON también se formatean los logs de Uvicorn (arranque, errores), para que todo lo que
    sale del contenedor sea una línea JSON por evento.
    """
    formatter = make_formatter(formato)
    app_logger = logging.getLogger("app")
    if not app_logger.handlers:
        app_logger.addHandler(logging.StreamHandler())
    for handler in app_logger.handlers:
        handler.setFormatter(formatter)
    app_logger.setLevel(logging.INFO)
    if formato == "json":
        for name in ("uvicorn", "uvicorn.error", "uvicorn.access"):
            for handler in logging.getLogger(name).handlers:
                handler.setFormatter(formatter)
