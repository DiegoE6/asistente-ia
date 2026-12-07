"""Receptor local mínimo del webhook saliente, para la demostración.

    uv run python -m scripts.receptor_webhook                 # escucha en http://127.0.0.1:9000/
    uv run python -m scripts.receptor_webhook --fallar 2      # responde 500 a las 2 primeras

Verifica la firma `X-Firma` con WEBHOOK_SECRETO_SALIDA (de .env, el mismo que usa la API) y
la ventana de 5 minutos, imprime lo que llega y responde 200 (o 401 si la firma no coincide).
Con `--fallar N` demuestra los reintentos con backoff de la API.

Solo escucha en 127.0.0.1: no queda expuesto a la red.
"""

import argparse
import json
import sys
from datetime import datetime
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

from app.config import get_settings
from app.integrations import signing


def handle(secret: str, body: bytes, firma: str | None) -> tuple[int, str]:
    """(código HTTP, línea para la consola). Separado del servidor para probarlo solo."""
    try:
        signing.verify(secret, firma, body)
    except signing.SignatureError as exc:
        return 401, f"RECHAZADO: {exc}"
    try:
        payload = json.loads(body)
    except ValueError:
        return 400, "RECHAZADO: el cuerpo no es JSON"
    if "text" in payload and len(payload) == 1:  # formato Slack
        return 200, f"firma OK · Slack:\n{payload['text']}"
    return 200, "firma OK · " + json.dumps(payload, ensure_ascii=False, indent=2)


def make_handler(secret: str, fail_first: int):
    state = {"failures_left": fail_first}

    class Handler(BaseHTTPRequestHandler):
        def do_POST(self):  # noqa: N802 (nombre que pide http.server)
            length = int(self.headers.get("Content-Length", 0))
            body = self.rfile.read(min(length, 1_000_000))
            stamp = datetime.now().strftime("%H:%M:%S")
            entrega = self.headers.get("X-Entrega-Id", "-")
            if state["failures_left"] > 0:
                state["failures_left"] -= 1
                print(f"[{stamp}] entrega {entrega}: respondo 500 a propósito (--fallar)")
                self.send_response(500)
                self.end_headers()
                return
            code, line = handle(secret, body, self.headers.get(signing.SIGNATURE_HEADER))
            print(f"[{stamp}] entrega {entrega}: {code} {line}", flush=True)
            self.send_response(code)
            self.end_headers()

        def log_message(self, *args):  # ya imprimimos lo importante
            pass

    return Handler


def main(argv: list[str] | None = None) -> None:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--puerto", type=int, default=9000)
    parser.add_argument("--fallar", type=int, default=0, help="responde 500 a las N primeras")
    args = parser.parse_args(argv)
    settings = get_settings()
    if settings.webhook_secreto_salida is None:
        sys.exit("Falta WEBHOOK_SECRETO_SALIDA en .env (el mismo que usa la API).")
    server = ThreadingHTTPServer(
        ("127.0.0.1", args.puerto),
        make_handler(settings.webhook_secreto_salida.get_secret_value(), args.fallar),
    )
    print(f"Receptor escuchando en http://127.0.0.1:{args.puerto}/ (Ctrl+C para salir)")
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        pass
    finally:
        server.server_close()


if __name__ == "__main__":
    main()
