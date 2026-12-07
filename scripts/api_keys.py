"""API keys de integración: crear, listar y revocar.

    uv run python -m scripts.api_keys crear --nombre interfaz-web --permisos lectura,agente,admin
    uv run python -m scripts.api_keys crear --nombre scada --permisos webhooks
    uv run python -m scripts.api_keys listar
    uv run python -m scripts.api_keys revocar <prefijo>

La key completa se muestra UNA sola vez, al crearla: en la base solo queda su SHA-256. Si se
pierde, se revoca y se crea otra. Permisos: lectura, agente, webhooks y admin (ver
`app/integrations/api_keys.py`). La interfaz web necesita lectura, agente y admin.
"""

import argparse
import sys

from app.config import get_settings
from app.db import connect
from app.integrations.api_keys import PERMISOS, ApiKeyRepository


def parse_permisos(value: str) -> list[str]:
    permisos = [p.strip() for p in value.split(",") if p.strip()]
    unknown = sorted(set(permisos) - set(PERMISOS))
    if not permisos or unknown:
        raise argparse.ArgumentTypeError(
            f"permisos inválidos: {', '.join(unknown) or '(vacío)'}; usa {', '.join(PERMISOS)}"
        )
    return sorted(set(permisos), key=PERMISOS.index)


def main(argv: list[str] | None = None) -> None:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    sub = parser.add_subparsers(dest="accion", required=True)
    crear = sub.add_parser("crear", help="crea una key y la muestra una sola vez")
    crear.add_argument("--nombre", required=True, help="para qué es (p. ej. scada, interfaz-web)")
    crear.add_argument("--permisos", required=True, type=parse_permisos, help="separados por coma")
    sub.add_parser("listar", help="lista las keys (sin el secreto)")
    revocar = sub.add_parser("revocar", help="revoca una key por su prefijo")
    revocar.add_argument("prefijo")
    args = parser.parse_args(argv)

    with connect(get_settings().database_url) as conn:
        repo = ApiKeyRepository(conn)
        if args.accion == "crear":
            created, key = repo.create(args.nombre, args.permisos)
            conn.commit()
            print(f"Key creada: {created.nombre} ({', '.join(created.permisos)})")
            print(f"\n    {key}\n")
            print("Guárdala ahora: no se vuelve a mostrar (en la base solo queda su hash).")
        elif args.accion == "listar":
            for item in repo.list():
                estado = "revocada" if item.revocada_en else "activa"
                uso = item.ultimo_uso_en.strftime("%Y-%m-%d %H:%M") if item.ultimo_uso_en else "-"
                print(
                    f"{item.prefijo}  {estado:8}  {item.nombre:20}  {','.join(item.permisos):30}"
                    f"  último uso: {uso}"
                )
        else:
            revoked = repo.revoke(args.prefijo)
            conn.commit()
            if revoked is None:
                sys.exit(f"No hay una key activa con prefijo {args.prefijo}.")
            print(f"Key {revoked.prefijo} ({revoked.nombre}) revocada.")


if __name__ == "__main__":
    main()
