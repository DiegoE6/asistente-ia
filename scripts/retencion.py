"""Retención: borra la bitácora vieja y los checkpoints de conversaciones v2 inactivas.

    uv run python -m scripts.retencion --simular   # solo cuenta lo que borraría
    uv run python -m scripts.retencion             # borra

- `bitacora_llm`: filas con más de RETENCION_BITACORA_DIAS (90) días. El feedback no se borra
  (es poco y sirve para comparar a largo plazo).
- Checkpoints de LangGraph: hilos cuyo último checkpoint tiene más de RETENCION_CHECKPOINTS_DIAS
  (30) días. Se borran con `delete_thread` de la biblioteca (quita `checkpoints`,
  `checkpoint_blobs` y `checkpoint_writes` del hilo). Un hilo con una orden esperando
  aprobación NO se borra: la persona todavía puede aprobarla o rechazarla.

- `limites_tasa` (fase 10): claves de rate limit cuyo TAT venció hace más de un día (un cliente
  que no ha vuelto). Borrarlas no cambia nada: una clave sin fila empieza con la cubeta llena.

Los mensajes de la conversación (`mensajes`) se quedan: son el historial que ve el usuario.
Nunca toca la base de la planta.
"""

import argparse
import logging

from langgraph.checkpoint.postgres import PostgresSaver

from app.config import get_settings
from app.db import connect
from app.graph.checkpoint import connect_checkpointer
from app.graph.stream import compile_graph, pending_interrupt, thread_config

logger = logging.getLogger(__name__)

OLD_LOG_SQL = "from bitacora_llm where creado_en < now() - make_interval(days => %s)"
OLD_LIMITS_SQL = "from limites_tasa where tat < now() - interval '1 day'"

# El timestamp de cada checkpoint vive dentro del JSON (`ts`); la biblioteca no tiene columna.
OLD_THREADS_SQL = """
select thread_id
from checkpoints
where checkpoint_ns = ''
group by thread_id
having max((checkpoint ->> 'ts')::timestamptz) < now() - make_interval(days => %s)
"""


def purge_log(url: str, days: int, simulate: bool) -> int:
    with connect(url) as conn:
        if simulate:
            return conn.execute(f"select count(*) as n {OLD_LOG_SQL}", (days,)).fetchone()["n"]
        deleted = conn.execute(f"delete {OLD_LOG_SQL}", (days,)).rowcount
        conn.commit()
        return deleted


def purge_rate_limits(url: str, simulate: bool) -> int:
    with connect(url) as conn:
        if simulate:
            return conn.execute(f"select count(*) as n {OLD_LIMITS_SQL}").fetchone()["n"]
        deleted = conn.execute(f"delete {OLD_LIMITS_SQL}").rowcount
        conn.commit()
        return deleted


def purge_checkpoints(url: str, days: int, simulate: bool) -> tuple[int, int]:
    """Devuelve (hilos borrados o por borrar, hilos conservados por aprobación pendiente)."""
    with connect_checkpointer(url) as conn:
        saver = PostgresSaver(conn)
        graph = compile_graph(saver)
        old = [row["thread_id"] for row in conn.execute(OLD_THREADS_SQL, (days,))]
        purged = kept = 0
        for thread_id in old:
            if pending_interrupt(graph.get_state(thread_config(thread_id))) is not None:
                kept += 1
                continue
            if not simulate:
                saver.delete_thread(thread_id)
            purged += 1
        return purged, kept


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--simular", action="store_true", help="solo cuenta, no borra")
    args = parser.parse_args()
    logging.basicConfig(level=logging.INFO, format="%(message)s")

    settings = get_settings()
    verb = "se borrarían" if args.simular else "borradas"
    rows = purge_log(settings.database_url, settings.retencion_bitacora_dias, args.simular)
    print(f"bitacora_llm: {rows} filas {verb} (más de {settings.retencion_bitacora_dias} días)")
    limits = purge_rate_limits(settings.database_url, args.simular)
    print(f"limites_tasa: {limits} claves {verb} (vencidas hace más de un día)")
    purged, kept = purge_checkpoints(
        settings.database_url, settings.retencion_checkpoints_dias, args.simular
    )
    verb = "se borrarían" if args.simular else "borrados"
    print(
        f"checkpoints: {purged} hilos {verb} (más de {settings.retencion_checkpoints_dias} días);"
        f" {kept} conservados por tener una orden esperando aprobación"
    )


if __name__ == "__main__":
    main()
