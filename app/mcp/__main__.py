"""`uv run python -m app.mcp`: el servidor MCP por stdio (Claude Code, Claude Desktop).

En stdio, stdout es el canal del protocolo: cualquier `print` lo corrompería. Los logs van a
stderr (el default de `logging.StreamHandler`), que el cliente guarda en su propio log.
"""

import logging

from app.config import get_settings
from app.mcp.deps import default_deps
from app.mcp.server import build_server
from app.observability.tracing import setup_tracing, shutdown_tracing

MCP_SERVICE_NAME = "asistente-ia-mcp"


def main() -> None:
    logging.basicConfig(level=logging.WARNING, format="%(levelname)s %(name)s: %(message)s")
    # Las trazas del servidor MCP salen con su propio nombre en Phoenix.
    settings = get_settings().model_copy(update={"otel_service_name": MCP_SERVICE_NAME})
    setup_tracing(settings)
    try:
        build_server(default_deps(settings)).run()  # transporte stdio
    finally:
        shutdown_tracing()


if __name__ == "__main__":
    main()
