"""Respaldo del modo producción: la base de Postgres y los archivos subidos (fase 11).

    uv run python -m scripts.respaldo                      # respaldos/AAAAMMDD-HHMMSS/
    uv run python -m scripts.respaldo --destino D:/respaldos

Deja en una carpeta nueva:
- `base.dump`: `pg_dump -Fc` (formato comprimido de Postgres; se restaura con pg_restore).
- `datos.tar.gz`: el volumen /app/data (bases SQLite y PDFs que subió el usuario). Sin esto, la
  base restaurada apuntaría a archivos que no existen.
- `manifiesto.json`: fecha y cuántas filas tenía cada tabla, para comprobar la restauración.

Corre en tu máquina (no dentro de un contenedor) con el compose de producción levantado: todo
pasa por `docker compose exec`, así que Postgres nunca se publica hacia afuera. Solo lee: no
cambia nada de la base. Restaurar: `scripts.restaurar`.
"""

from __future__ import annotations

import argparse
import json
import subprocess
import sys
from dataclasses import dataclass
from datetime import datetime
from pathlib import Path

COMPOSE_FILE = "docker-compose.prod.yml"
ENV_FILE = ".env.prod"
DB_USER = "asistente"
DB_NAME = "asistente"

# Cuenta las filas de cada tabla de `public` en UNA consulta: query_to_xml ejecuta el
# count(*) de cada tabla y xpath saca el número del XML que devuelve.
COUNTS_SQL = (
    "select table_name, (xpath('/row/c/text()', query_to_xml(format("
    "'select count(*) as c from %I.%I', table_schema, table_name), false, true, '')))[1]::text "
    "from information_schema.tables where table_schema = 'public' "
    "and table_type = 'BASE TABLE' order by 1"
)


@dataclass(frozen=True)
class Compose:
    """Arma los comandos `docker compose` del modo producción."""

    file: str = COMPOSE_FILE
    env_file: str = ENV_FILE

    def cmd(self, *args: str) -> list[str]:
        return ["docker", "compose", "-f", self.file, "--env-file", self.env_file, *args]

    def exec(self, service: str, *args: str) -> list[str]:
        # -T: sin terminal, para poder mandar y recibir bytes por stdin/stdout.
        return self.cmd("exec", "-T", service, *args)

    def psql(self, database: str, sql: str) -> list[str]:
        return self.exec(
            "db", "psql", "-U", DB_USER, "-d", database, "-v", "ON_ERROR_STOP=1", "-At", "-c", sql
        )


def parse_counts(output: str) -> dict[str, int]:
    """`tabla|filas` por línea (salida de psql -At) -> {tabla: filas}."""
    counts: dict[str, int] = {}
    for line in output.strip().splitlines():
        if "|" in line:
            table, count = line.rsplit("|", 1)
            counts[table] = int(count)
    return counts


def run(cmd: list[str], *, stdout=None, stdin=None) -> subprocess.CompletedProcess:
    result = subprocess.run(cmd, stdout=stdout or subprocess.PIPE, stdin=stdin, check=False)
    if result.returncode != 0:
        raise SystemExit(f"Falló: {' '.join(cmd[:8])}... (código {result.returncode})")
    return result


def table_counts(compose: Compose, database: str) -> dict[str, int]:
    return parse_counts(run(compose.psql(database, COUNTS_SQL)).stdout.decode())


def backup(compose: Compose, folder: Path) -> dict:
    folder.mkdir(parents=True, exist_ok=False)
    counts = table_counts(compose, DB_NAME)
    with (folder / "base.dump").open("wb") as out:
        run(compose.exec("db", "pg_dump", "-U", DB_USER, "-d", DB_NAME, "-Fc"), stdout=out)
    with (folder / "datos.tar.gz").open("wb") as out:
        run(compose.exec("api", "tar", "czf", "-", "-C", "/app/data", "."), stdout=out)
    manifest = {
        "fecha": datetime.now().astimezone().isoformat(timespec="seconds"),
        "base": DB_NAME,
        "conteos": counts,
    }
    (folder / "manifiesto.json").write_text(
        json.dumps(manifest, ensure_ascii=False, indent=2), encoding="utf-8"
    )
    return manifest


def main(argv: list[str] | None = None) -> None:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--destino", type=Path, default=Path("respaldos"))
    parser.add_argument("--compose", default=COMPOSE_FILE)
    parser.add_argument("--env-file", default=ENV_FILE)
    args = parser.parse_args(argv)
    folder = args.destino / datetime.now().strftime("%Y%m%d-%H%M%S")
    manifest = backup(Compose(args.compose, args.env_file), folder)
    sizes = {p.name: p.stat().st_size for p in folder.iterdir()}
    print(f"Respaldo en {folder}")
    for name, size in sorted(sizes.items()):
        print(f"  {name:<16} {size / 1024:>10.1f} KB")
    total = sum(manifest["conteos"].values())
    print(f"  {len(manifest['conteos'])} tablas, {total} filas")


if __name__ == "__main__":
    sys.exit(main())
