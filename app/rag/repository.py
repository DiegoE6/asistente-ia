"""Fragmentos de los manuales en Postgres: guardarlos y buscarlos (vector y texto)."""

import re
from dataclasses import dataclass
from uuid import UUID

import psycopg
from pgvector import Vector
from pgvector.psycopg import register_vector

from app.rag.chunking import Chunk

# Palabras que no ayudan a la búsqueda de texto (español e inglés). Lo demás de una pregunta en
# español casi nunca aparece en un manual en inglés, y no estorba: la consulta es con OR.
STOPWORDS = {
    "a", "al", "como", "con", "cual", "cuando", "de", "del", "el", "en", "es", "esta", "este",
    "hay", "la", "las", "le", "lo", "los", "me", "mi", "para", "por", "que", "qué", "se", "si",
    "su", "un", "una", "y", "o", "and", "for", "in", "is", "of", "on", "or", "the", "to", "with",
}  # fmt: skip
WORD_RE = re.compile(r"[0-9a-záéíóúüñ]+(?:-[0-9a-záéíóúüñ]+)*")


@dataclass
class Hit:
    """Un fragmento encontrado, con el puntaje de la búsqueda que lo trajo."""

    fragmento_id: UUID
    manual_id: UUID
    manual: str  # nombre del archivo
    equipo_modelo: str | None
    numero_pagina: int
    seccion: str | None
    texto: str
    puntaje: float


@dataclass
class Filters:
    manual_id: UUID | None = None
    equipo_modelo: str | None = None


def text_query_terms(query: str) -> list[str]:
    """Términos para la búsqueda de texto, normalizados igual que la columna `busqueda`.

    "¿Qué reviso con la E-214?" -> ['reviso', 'e214', '214']. Los códigos se juntan sin guion
    ('e214'), y "E 214" o "EX 03" (letras cortas + número) también se juntan.
    """
    tokens = WORD_RE.findall(query.lower())
    terms: list[str] = []
    for token in tokens:
        if "-" in token:
            terms.append(token.replace("-", ""))
            terms.extend(token.split("-"))
        else:
            terms.append(token)
    for first, second in zip(tokens, tokens[1:], strict=False):
        if first.isalpha() and len(first) <= 3 and second.isdigit():
            terms.append(first + second)
    unique = dict.fromkeys(t for t in terms if len(t) >= 2 and t not in STOPWORDS)
    return list(unique)


def _filters_sql(filters: Filters) -> tuple[str, list]:
    clauses, params = [], []
    if filters.manual_id is not None:
        clauses.append("f.manual_id = %s")
        params.append(filters.manual_id)
    if filters.equipo_modelo:
        clauses.append("lower(m.equipo_modelo) = lower(%s)")
        params.append(filters.equipo_modelo.strip())
    return "".join(f" and {clause}" for clause in clauses), params


SELECT_HIT = (
    "select f.id as fragmento_id, f.manual_id, m.nombre_archivo as manual, m.equipo_modelo,"
    " f.numero_pagina, f.seccion, f.texto"
)


class FragmentRepository:
    def __init__(self, conn: psycopg.Connection) -> None:
        self.conn = conn
        register_vector(conn)  # para que psycopg sepa mandar y leer el tipo `vector`

    def replace_for_manual(
        self, manual_id: UUID, chunks: list[Chunk], embeddings: list[list[float]], model: str
    ) -> int:
        """Borra los fragmentos del manual y guarda los nuevos, en una sola transacción."""
        with self.conn.transaction():
            self.conn.execute("delete from fragmentos_manual where manual_id = %s", (manual_id,))
            with self.conn.cursor() as cursor:
                cursor.executemany(
                    "insert into fragmentos_manual (manual_id, numero_pagina, seccion, texto,"
                    " tokens, modelo_embedding, embedding) values (%s, %s, %s, %s, %s, %s, %s)",
                    [
                        (
                            manual_id,
                            c.numero_pagina,
                            c.seccion,
                            c.texto,
                            c.tokens,
                            model,
                            Vector(e),
                        )
                        for c, e in zip(chunks, embeddings, strict=True)
                    ],
                )
        return len(chunks)

    def count_for_manual(self, manual_id: UUID) -> int:
        row = self.conn.execute(
            "select count(*) as n from fragmentos_manual where manual_id = %s", (manual_id,)
        ).fetchone()
        return row["n"]

    def manuals_to_index(self, model: str) -> list[UUID]:
        """Manuales con páginas con texto que no tienen fragmentos de `model`."""
        rows = self.conn.execute(
            "select m.id from manuales m"
            " where exists (select 1 from paginas_manual p"
            "               where p.manual_id = m.id and not p.requiere_ocr)"
            " and not exists (select 1 from fragmentos_manual f"
            "                 where f.manual_id = m.id and f.modelo_embedding = %s)"
            " order by m.creado_en",
            (model,),
        ).fetchall()
        return [row["id"] for row in rows]

    def search_vector(self, embedding: list[float], limit: int, filters: Filters) -> list[Hit]:
        """Los más cercanos por distancia coseno; puntaje = similitud (1 - distancia)."""
        where, params = _filters_sql(filters)
        # Con filtros, el índice HNSW puede devolver menos de `limit` filas (filtra después de
        # buscar). iterative_scan (pgvector >= 0.8) sigue buscando hasta juntar `limit`.
        # SET LOCAL dura solo hasta el final de la transacción de esta petición.
        self.conn.execute("set local hnsw.iterative_scan = strict_order")
        vector = Vector(embedding)
        rows = self.conn.execute(
            f"{SELECT_HIT}, 1 - (f.embedding <=> %s) as puntaje"
            " from fragmentos_manual f join manuales m on m.id = f.manual_id"
            f" where true{where} order by f.embedding <=> %s limit %s",
            [vector, *params, vector, limit],
        ).fetchall()
        return [Hit(**row) for row in rows]

    def search_text(self, terms: list[str], limit: int, filters: Filters) -> list[Hit]:
        """Full text con `ts_rank`; los términos se unen con OR (`|`)."""
        if not terms:
            return []
        where, params = _filters_sql(filters)
        # Los términos solo tienen letras y números (text_query_terms), así que es seguro
        # armarlos en el texto del tsquery; el valor va como parámetro, nunca en el SQL.
        tsquery = " | ".join(f"'{term}'" for term in terms)
        rows = self.conn.execute(
            f"{SELECT_HIT}, ts_rank(f.busqueda, q) as puntaje"
            " from fragmentos_manual f join manuales m on m.id = f.manual_id,"
            " to_tsquery('simple', %s) q"
            f" where f.busqueda @@ q{where} order by puntaje desc limit %s",
            [tsquery, *params, limit],
        ).fetchall()
        return [Hit(**row) for row in rows]
