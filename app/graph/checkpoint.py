"""Checkpointer de Postgres de LangGraph: guarda el estado del grafo por conversación.

Con él se puede pausar (interrupt), reanudar en otra petición y recordar los turnos
anteriores. Crea y usa sus propias tablas: `checkpoint_migrations`, `checkpoints`,
`checkpoint_blobs` y `checkpoint_writes` (no son de nuestras migraciones).

La conexión debe ir en autocommit y con `prepare_threshold=0`, como pide la biblioteca.
"""

import psycopg
from langgraph.checkpoint.postgres import PostgresSaver
from psycopg.rows import dict_row


def connect_checkpointer(url: str) -> psycopg.Connection:
    return psycopg.connect(
        url, autocommit=True, prepare_threshold=0, row_factory=dict_row, connect_timeout=5
    )


def setup_checkpointer(url: str) -> None:
    """Crea o actualiza las tablas del checkpointer (lo llama el lifespan al arrancar)."""
    with connect_checkpointer(url) as conn:
        PostgresSaver(conn).setup()
