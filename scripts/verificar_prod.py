"""Comprueba desde afuera que el modo producción quedó cerrado como debe (fase 11).

    uv run python -m scripts.verificar_prod
    uv run python -m scripts.verificar_prod --usuario diego          # pide la contraseña
    uv run python -m scripts.verificar_prod --api-key aia_...         # o env ASISTENTE_API_KEY

Sin credenciales revisa lo que debe estar CERRADO:
- La interfaz pide contraseña (401 con WWW-Authenticate: Basic).
- La API sin key responde 401; /docs, /health y /openapi.json no se exponen (404).
- Los headers de seguridad están presentes y no se anuncia el servidor.
- HTTP redirige a HTTPS.
- Los puertos de la API (8000), la interfaz (3000) y Postgres (5432) no responden en esta máquina
  (si corre el compose de desarrollo, su Postgres sí ocupa 5432) y en el compose de producción
  solo caddy publica puertos.
- Desde los contenedores caddy y web no se llega a Postgres (red interna).

Con --usuario revisa además que la interfaz abra y que su key de la API funcione (lo que se ve
en el navegador). Con --api-key, que una key válida pase por el proxy.

El certificado se valida contra la CA local de Caddy (la copia del contenedor), y la conexión va
a PROXY_IP con el nombre DOMINIO (SNI), sin depender de cómo resuelva *.localhost Windows.
Solo hace GET: no escribe nada. Nunca imprime contraseñas ni keys.
"""

from __future__ import annotations

import argparse
import base64
import getpass
import http.client
import json
import os
import socket
import ssl
import subprocess
import sys
import tempfile
from dataclasses import dataclass, field
from pathlib import Path

from scripts.respaldo import COMPOSE_FILE, ENV_FILE, Compose

CA_PATH_IN_CADDY = "/data/caddy/pki/authorities/local/root.crt"
REQUIRED_HEADERS = {
    "strict-transport-security": "max-age=",
    "x-content-type-options": "nosniff",
    "x-frame-options": "DENY",
    "referrer-policy": "strict-origin-when-cross-origin",
    "content-security-policy": "default-src 'self'",
    "permissions-policy": "camera=()",
}
FORBIDDEN_HEADERS = ("server", "x-powered-by")
CLOSED_PORTS = (8000, 3000, 5432)


@dataclass
class Response:
    status: int
    headers: dict[str, str] = field(default_factory=dict)
    body: bytes = b""


@dataclass
class Check:
    nombre: str
    ok: bool
    detalle: str = ""


def missing_security_headers(headers: dict[str, str]) -> list[str]:
    """Headers de seguridad que faltan o no tienen el valor esperado, y los que sobran."""
    problems = [
        name for name, expected in REQUIRED_HEADERS.items() if expected not in headers.get(name, "")
    ]
    problems += [f"sobra {name}" for name in FORBIDDEN_HEADERS if name in headers]
    return problems


def basic_auth(user: str, password: str) -> str:
    return "Basic " + base64.b64encode(f"{user}:{password}".encode()).decode()


class SniHTTPSConnection(http.client.HTTPSConnection):
    """Se conecta a una IP pero presenta otro nombre (SNI y validación del certificado)."""

    def __init__(self, ip: str, server_name: str, context: ssl.SSLContext, timeout: float):
        super().__init__(ip, 443, timeout=timeout, context=context)
        self.server_name = server_name

    def connect(self) -> None:
        sock = socket.create_connection((self.host, self.port), self.timeout)
        self.sock = self._context.wrap_socket(sock, server_hostname=self.server_name)


class Client:
    def __init__(self, ip: str, domain: str, context: ssl.SSLContext, timeout: float = 15):
        self.ip, self.domain, self.context, self.timeout = ip, domain, context, timeout

    def get(self, path: str, headers: dict[str, str] | None = None) -> Response:
        conn = SniHTTPSConnection(self.ip, self.domain, self.context, self.timeout)
        try:
            conn.request("GET", path, headers={"Host": self.domain, **(headers or {})})
            resp = conn.getresponse()
            body = resp.read(65536)
            return Response(resp.status, {k.lower(): v for k, v in resp.getheaders()}, body)
        finally:
            conn.close()

    def get_http(self, path: str) -> Response:
        conn = http.client.HTTPConnection(self.ip, 80, timeout=self.timeout)
        try:
            conn.request("GET", path, headers={"Host": self.domain})
            resp = conn.getresponse()
            return Response(resp.status, {k.lower(): v for k, v in resp.getheaders()})
        finally:
            conn.close()


def port_closed(port: int, host: str = "127.0.0.1") -> bool:
    try:
        with socket.create_connection((host, port), timeout=2):
            return False
    except OSError:
        return True


def published_services(ps_json: str) -> set[str]:
    """Servicios del compose que publican algún puerto en la máquina (salida de `ps --format
    json`: un objeto por línea, o una lista en versiones viejas de compose)."""
    text = ps_json.strip()
    rows = json.loads(text) if text.startswith("[") else [json.loads(x) for x in text.splitlines()]
    return {
        row["Service"]
        for row in rows
        if any(p.get("PublishedPort") for p in row.get("Publishers") or [])
    }


def reaches_db(compose: Compose, service: str) -> bool:
    """¿El contenedor `service` alcanza a db:5432? (wget de busybox; en caddy y web existe)."""
    result = subprocess.run(
        compose.exec(service, "wget", "-q", "-T", "3", "-O", "/dev/null", "http://db:5432/"),
        capture_output=True,
        check=False,
    )
    # "bad address" = no resuelve el nombre; cualquier conexión aceptada mostraría otro error.
    return b"bad address" not in result.stderr and b"timed out" not in result.stderr


def caddy_context(compose: Compose) -> ssl.SSLContext:
    result = subprocess.run(
        compose.exec("caddy", "cat", CA_PATH_IN_CADDY), capture_output=True, check=False
    )
    if result.returncode != 0 or not result.stdout:
        print("No se pudo leer la CA local de Caddy; se usan las CA del sistema.")
        return ssl.create_default_context()
    with tempfile.NamedTemporaryFile("wb", suffix=".crt", delete=False) as tmp:
        tmp.write(result.stdout)
    try:
        return ssl.create_default_context(cafile=tmp.name)
    finally:
        Path(tmp.name).unlink(missing_ok=True)


def run_checks(
    client: Client,
    compose: Compose | None,
    user: str | None,
    password: str | None,
    api_key: str | None,
) -> list[Check]:
    checks: list[Check] = []

    ui = client.get("/")
    checks.append(
        Check(
            "Interfaz sin contraseña -> 401 Basic",
            ui.status == 401 and "basic" in ui.headers.get("www-authenticate", "").lower(),
            f"HTTP {ui.status}",
        )
    )
    problems = missing_security_headers(ui.headers)
    checks.append(Check("Headers de seguridad", not problems, ", ".join(problems) or "completos"))

    api = client.get("/v1/fuentes")
    checks.append(Check("API sin key -> 401", api.status == 401, f"HTTP {api.status}"))
    api_headers = missing_security_headers(api.headers)
    checks.append(Check("Headers también en la API", not api_headers, ", ".join(api_headers)))
    for path in ("/docs", "/health", "/openapi.json"):
        resp = client.get(path)
        checks.append(Check(f"{path} no se expone -> 404", resp.status == 404, f"{resp.status}"))

    redirect = client.get_http("/")
    checks.append(
        Check(
            "HTTP redirige a HTTPS",
            redirect.status in (301, 302, 307, 308)
            and redirect.headers.get("location", "").startswith("https://"),
            f"HTTP {redirect.status}",
        )
    )
    for port in CLOSED_PORTS:
        checks.append(Check(f"Puerto {port} cerrado en esta máquina", port_closed(port)))

    if compose is not None:
        # Más preciso que tocar los puertos: el Postgres de desarrollo (docker-compose.yml) sí
        # publica 5432 y haría fallar la revisión de arriba aunque producción esté cerrada.
        ps = subprocess.run(compose.cmd("ps", "--format", "json"), capture_output=True, check=False)
        published = published_services(ps.stdout.decode())
        checks.append(
            Check(
                "Solo caddy publica puertos (compose de producción)",
                published == {"caddy"},
                ", ".join(sorted(published)) or "ninguno",
            )
        )
        for service in ("caddy", "web"):
            isolated = not reaches_db(compose, service)
            checks.append(Check(f"{service} no alcanza a Postgres", isolated))

    if user and password:
        auth = {"Authorization": basic_auth(user, password)}
        page = client.get("/", auth)
        checks.append(Check("Interfaz con contraseña -> 200", page.status == 200, f"{page.status}"))
        sources = client.get("/api/v1/fuentes", auth)
        checks.append(
            Check(
                "La key de la interfaz funciona (/api/v1/fuentes)",
                sources.status == 200,
                f"HTTP {sources.status}",
            )
        )
    if api_key:
        keyed = client.get("/v1/fuentes", {"X-API-Key": api_key})
        checks.append(Check("API con key -> 200", keyed.status == 200, f"HTTP {keyed.status}"))
    return checks


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--dominio", default="asistente.localhost")
    parser.add_argument("--ip", default="127.0.0.1", help="IP donde escucha Caddy (PROXY_IP)")
    parser.add_argument("--usuario", help="usuario del candado (la contraseña se pide aparte)")
    parser.add_argument("--api-key", default=os.environ.get("ASISTENTE_API_KEY"))
    parser.add_argument("--sin-docker", action="store_true", help="no usa docker compose exec")
    parser.add_argument("--compose", default=COMPOSE_FILE)
    parser.add_argument("--env-file", default=ENV_FILE)
    args = parser.parse_args(argv)
    compose = None if args.sin_docker else Compose(args.compose, args.env_file)
    context = caddy_context(compose) if compose else ssl.create_default_context()
    password = None
    if args.usuario:
        password = os.environ.get("UI_CLAVE") or getpass.getpass("Contraseña de la interfaz: ")
    client = Client(args.ip, args.dominio, context)
    checks = run_checks(client, compose, args.usuario, password, args.api_key)
    for check in checks:
        mark = "OK   " if check.ok else "FALLA"
        print(f"[{mark}] {check.nombre}" + (f"  ({check.detalle})" if check.detalle else ""))
    failed = sum(not c.ok for c in checks)
    print(f"\n{len(checks) - failed}/{len(checks)} comprobaciones bien.")
    return 1 if failed else 0


if __name__ == "__main__":
    sys.exit(main())
