import json
import logging

from app.observability.context import end_request, start_request
from app.observability.logs import JsonFormatter, configure_logging, make_formatter


def record(msg: str = "hola %s", args: tuple = ("mundo",)) -> logging.LogRecord:
    return logging.LogRecord("app.prueba", logging.INFO, __file__, 1, msg, args, None)


def test_json_has_basic_fields_without_request():
    data = json.loads(JsonFormatter().format(record()))
    assert data["nivel"] == "INFO"
    assert data["logger"] == "app.prueba"
    assert data["mensaje"] == "hola mundo"
    assert data["ts"].endswith("+00:00")
    assert "trace_id" not in data


def test_json_includes_trace_id_and_endpoint_inside_a_request():
    token = start_request("abc123", "/v1/agente/preguntar")
    try:
        data = json.loads(JsonFormatter().format(record()))
    finally:
        end_request(token)
    assert data["trace_id"] == "abc123"
    assert data["endpoint"] == "v1"


def test_json_keeps_accents_and_one_line():
    line = JsonFormatter().format(record("válvula\nsegunda línea", ()))
    assert "\n" not in line
    assert json.loads(line)["mensaje"] == "válvula\nsegunda línea"


def test_json_includes_exception():
    try:
        raise ValueError("falla")
    except ValueError:
        import sys

        rec = logging.LogRecord("app", logging.ERROR, __file__, 1, "x", (), sys.exc_info())
    assert "ValueError: falla" in json.loads(JsonFormatter().format(rec))["error"]


def test_make_formatter_by_setting():
    assert isinstance(make_formatter("json"), JsonFormatter)
    assert not isinstance(make_formatter("texto"), JsonFormatter)


def test_configure_logging_switches_app_handlers():
    app_logger = logging.getLogger("app")
    try:
        configure_logging("json")
        assert all(isinstance(h.formatter, JsonFormatter) for h in app_logger.handlers)
        configure_logging("texto")
        assert not any(isinstance(h.formatter, JsonFormatter) for h in app_logger.handlers)
    finally:
        configure_logging("texto")
