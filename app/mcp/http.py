"""Transporte HTTP (streamable) opcional del servidor MCP, en `/mcp` de la API.

Solo se monta si `MCP_TOKEN` tiene valor, y tiene tres candados:
1. Bearer token, comparado en tiempo constante (`secrets.compare_digest`): 401 si falta o no
   coincide.
2. Solo conexiones desde la misma máquina (127.0.0.1 o ::1): 403 para las demás. Docker publica
   el puerto 8000 en todas las interfaces; esto evita que alguien de la red local entre. Por lo
   mismo, con la API dentro de Docker las peticiones llegan desde la red del contenedor y se
   rechazan: el HTTP es para la API corriendo local con `uv run fastapi dev`.
3. La protección contra DNS rebinding del SDK: solo acepta los hosts 127.0.0.1 y localhost.

La búsqueda corre en el mismo proceso de la API (el modelo de embeddings ya está cargado).
El SDK solo trae autenticación OAuth (requiere un servidor de autorización); para un token
fijo en una sola máquina bastan estas líneas.
"""

import json
import secrets
from collections.abc import AsyncIterator, Callable
from contextlib import AbstractAsyncContextManager, asynccontextmanager

from fastapi import FastAPI
from starlette.datastructures import Headers
from starlette.routing import Route
from starlette.types import ASGIApp, Receive, Scope, Send

from app.config import Settings
from app.mcp.deps import McpDeps, default_deps
from app.mcp.server import build_server

MCP_PATH = "/mcp"
LOOPBACK = frozenset({"127.0.0.1", "::1"})


async def _reject(send: Send, status: int, message: str, headers: dict[str, str]) -> None:
    body = json.dumps({"detail": message}, ensure_ascii=False).encode()
    raw_headers = [(b"content-type", b"application/json"), (b"content-length", b"%d" % len(body))]
    raw_headers += [(k.encode(), v.encode()) for k, v in headers.items()]
    await send({"type": "http.response.start", "status": status, "headers": raw_headers})
    await send({"type": "http.response.body", "body": body})


class McpHttpGuard:
    """App ASGI que revisa los candados 1 y 2 y le pasa la petición al servidor MCP.

    El servidor de adentro (`inner`) se crea en cada arranque de la API: el administrador de
    sesiones del SDK solo puede correr una vez por instancia.
    """

    def __init__(self, token: str) -> None:
        self._expected = f"Bearer {token}".encode()
        self.inner: ASGIApp | None = None

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        client = scope.get("client")
        if not client or client[0] not in LOOPBACK:
            await _reject(send, 403, "El servidor MCP solo acepta conexiones locales.", {})
            return
        given = Headers(scope=scope).get("authorization", "").encode()
        if not secrets.compare_digest(given, self._expected):
            await _reject(
                send, 401, "Falta el token o no es válido.", {"www-authenticate": "Bearer"}
            )
            return
        if self.inner is None:
            await _reject(send, 503, "El servidor MCP no está listo.", {})
            return
        await self.inner(scope, receive, send)


def mount_mcp(
    app: FastAPI,
    settings: Settings,
    make_deps: Callable[[Settings], McpDeps] | None = None,
) -> Callable[[], AbstractAsyncContextManager[None]] | None:
    """Agrega `/mcp` a la app si hay MCP_TOKEN. Devuelve lo que el lifespan de la API debe
    correr mientras está arriba (el administrador de sesiones), o None si no se montó."""
    if settings.mcp_token is None:
        return None
    guard = McpHttpGuard(settings.mcp_token.get_secret_value())
    # Una ruta exacta (no un Mount): así la URL es /mcp, sin la diagonal final.
    app.router.routes.append(Route(MCP_PATH, endpoint=guard))
    build_deps = make_deps or (lambda s: default_deps(s, in_process_search=True))

    @asynccontextmanager
    async def run() -> AsyncIterator[None]:
        server = build_server(build_deps(settings))
        guard.inner = server.streamable_http_app(streamable_http_path=MCP_PATH)
        try:
            async with server.session_manager.run():
                yield
        finally:
            guard.inner = None

    return run
