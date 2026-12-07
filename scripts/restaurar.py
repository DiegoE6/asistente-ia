"""Restaura un respaldo de `scripts.respaldo` (fase 11).

    # Prueba (por defecto): en una base NUEVA, sin tocar la de producción, y compara las filas.
    uv run python -m scripts.restaurar respaldos/20261207-120000
    uv run python -m scripts.restaurar respaldos/20261207-120000 --destino otra --borrar-al-final

    # Recuperación real: reemplaza la base y los archivos de producción. Pide confirmación.
    uv run python -m scripts.restaurar respaldos/20261207-120000 --reemplazar

Modo prueba: crea la base `--destino` (se niega si ya existe), restaura ahí y compara el
número de filas de cada tabla con el manifiesto del respaldo. Con --borrar-al-final la borra.

Modo --reemplazar: detiene api y web, borra la base `asistente` (DROP DATABASE ... WITH FORCE),
la crea vacía, restaura, reemplaza el contenido del volumen de datos y vuelve a levantar todo.
Es destructivo: escribe "reemplazar" para confirmar (o --si, para scripts).
"""

from __future__ import annotations

import argparse
import json
import re
import sys
from pathlib import Path

from scripts.respaldo import (
    COMPOSE_FILE,
    DB_NAME,
    DB_USER,
    ENV_FILE,
    Compose,
    run,
    table_counts,
)

SAFE_NAME = re.compile(r"^[a-z_][a-z0-9_]{0,62}$")
CONFIRM_WORD = "reemplazar"


def compare_counts(expected: dict[str, int], actual: dict[str, int]) -> list[str]:
    """Diferencias entre el manifiesto y la base restaurada (vacío = coinciden)."""
    problems = []
    for table in sorted(set(expected) | set(actual)):
        want, got = expected.get(table), actual.get(table)
        if want != got:
            problems.append(f"{table}: respaldo {want}, restaurada {got}")
    return problems


def database_exists(compose: Compose, name: str) -> bool:
    sql = f"select 1 from pg_database where datname = '{name}'"
    return run(compose.psql("postgres", sql)).stdout.decode().strip() == "1"


def restore_into(compose: Compose, folder: Path, name: str) -> None:
    with (folder / "base.dump").open("rb") as dump:
        # --no-owner: los objetos quedan del usuario que restaura. --exit-on-error: si algo
        # falla, se detiene en vez de dejar una base a medias sin avisar.
        run(
            compose.exec(
                "db", "pg_restore", "-U", DB_USER, "-d", name, "--no-owner", "--exit-on-error"
            ),
            stdin=dump,
        )


def restore_and_check(compose: Compose, folder: Path, name: str, drop_after: bool) -> int:
    if not SAFE_NAME.match(name) or name == DB_NAME:
        raise SystemExit(f"Nombre de base inválido para la prueba: {name!r}")
    if database_exists(compose, name):
        raise SystemExit(f"La base {name} ya existe: usa otro --destino o bórrala antes.")
    expected = json.loads((folder / "manifiesto.json").read_text(encoding="utf-8"))["conteos"]
    run(compose.psql("postgres", f"create database {name}"))
    try:
        restore_into(compose, folder, name)
        problems = compare_counts(expected, table_counts(compose, name))
    finally:
        if drop_after:
            run(compose.psql("postgres", f"drop database {name} with (force)"))
    total = sum(expected.values())
    if problems:
        print(f"La restauración en {name} NO coincide con el respaldo:")
        for problem in problems:
            print(f"  - {problem}")
        return 1
    print(f"Restaurado en {name}: {len(expected)} tablas y {total} filas, igual que el respaldo.")
    if drop_after:
        print(f"Base de prueba {name} borrada.")
    return 0


def replace_production(compose: Compose, folder: Path) -> int:
    run(compose.cmd("stop", "api", "web"))
    run(compose.psql("postgres", f"drop database if exists {DB_NAME} with (force)"))
    run(compose.psql("postgres", f"create database {DB_NAME}"))
    restore_into(compose, folder, DB_NAME)
    with (folder / "datos.tar.gz").open("rb") as tar:
        # Un contenedor de un solo uso con el volumen de datos: borra lo que hay y desempaca.
        script = "find /app/data -mindepth 1 -delete && tar xzf - -C /app/data"
        run(
            compose.cmd(
                "run", "--rm", "--no-deps", "-T", "--entrypoint", "sh", "api", "-c", script
            ),
            stdin=tar,
        )
    run(compose.cmd("up", "-d"))
    print("Producción restaurada desde", folder)
    return 0


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("carpeta", type=Path, help="carpeta del respaldo (con base.dump)")
    parser.add_argument("--destino", default="asistente_restaurada", help="base nueva (prueba)")
    parser.add_argument("--borrar-al-final", action="store_true", help="borra la base de prueba")
    parser.add_argument("--reemplazar", action="store_true", help="reemplaza producción")
    parser.add_argument("--si", action="store_true", help="no pide confirmación")
    parser.add_argument("--compose", default=COMPOSE_FILE)
    parser.add_argument("--env-file", default=ENV_FILE)
    args = parser.parse_args(argv)
    if not (args.carpeta / "base.dump").exists():
        raise SystemExit(f"No hay base.dump en {args.carpeta}")
    compose = Compose(args.compose, args.env_file)
    if not args.reemplazar:
        return restore_and_check(compose, args.carpeta, args.destino, args.borrar_al_final)
    if not args.si:
        warning = "Esto BORRA la base y los archivos de producción."
        answer = input(f'{warning} Escribe "{CONFIRM_WORD}": ')
        if answer.strip() != CONFIRM_WORD:
            print("Cancelado.")
            return 1
    return replace_production(compose, args.carpeta)


if __name__ == "__main__":
    sys.exit(main())
