"""Fragmentos contra el Postgres real (columna tsvector generada, HNSW, cascade).

Se corren solo a mano, con la base levantada: `uv run pytest -m integration`.
Cada prueba trabaja dentro de una transacción que se deshace al final: no deja datos.
No descargan modelos: usan el embedder falso (vectores de 768 dimensiones).
"""

from uuid import uuid4

import psycopg
import pytest

from app.db import connect
from app.manuals.extract import PageText
from app.manuals.repository import ManualRepository
from app.migrations import apply_migrations
from app.rag.chunking import Chunk
from app.rag.repository import Filters, FragmentRepository, text_query_terms
from tests.fake_rag import FakeEmbedder

pytestmark = pytest.mark.integration


@pytest.fixture(scope="module", autouse=True)
def migrated():
    try:
        with connect() as conn:
            apply_migrations(conn)
    except psycopg.OperationalError:
        pytest.skip("Postgres no está levantado (docker compose up -d db)")


@pytest.fixture
def conn():
    connection = connect()
    # Abre la transacción desde ya: así los `with conn.transaction()` de los repositorios
    # quedan como savepoints dentro de ella y el rollback del final también los deshace.
    connection.execute("select 1")
    yield connection
    connection.rollback()  # nada de lo que hizo la prueba queda guardado
    connection.close()


def add_manual(conn, equipo: str, pages: list[tuple[int, str, str]]):
    manuals = ManualRepository(conn)
    fragments = FragmentRepository(conn)
    embedder = FakeEmbedder()
    manual = manuals.create(
        manual_id=uuid4(),
        nombre_archivo=f"{equipo}-prueba.pdf",
        equipo_modelo=equipo,
        idioma="en",
        ruta_archivo=f"pruebas/{uuid4()}.pdf",
        pages=[PageText(numero_pagina=p, texto=t, requiere_ocr=False) for p, _, t in pages],
    )
    chunks = [Chunk(p, s, t, len(t) // 4) for p, s, t in pages]
    fragments.replace_for_manual(
        manual.id, chunks, embedder.embed_passages([t for _, _, t in pages]), "fake-embedder"
    )
    return manual, fragments, embedder


def test_columna_tsvector_encuentra_codigos_con_y_sin_guion(conn):
    manual, fragments, _ = add_manual(
        conn,
        "ZX-01",
        [
            (6, "5. Alarm codes", "E-214 main motor bearing high vibration, bearing 6316-C3."),
            (9, "6.6 Gearbox", "Top up with ISO VG 220 oil."),
        ],
    )
    filters = Filters(manual_id=manual.id)

    for query in ("alarma E-214", "alarma e214", "la E 214", "rodamiento 6316-c3"):
        hits = fragments.search_text(text_query_terms(query), 5, filters)
        assert [h.numero_pagina for h in hits] == [6], query


def test_busqueda_vectorial_con_filtro_trae_k_resultados(conn):
    pages = [(n, f"Sec {n}", f"bearing vibration check number {n}") for n in range(1, 31)]
    target, fragments, embedder = add_manual(conn, "ZX-02", pages)
    add_manual(conn, "ZX-03", pages)  # otro manual con el mismo texto

    hits = fragments.search_vector(
        embedder.embed_query("bearing vibration"), 10, Filters(manual_id=target.id)
    )

    assert len(hits) == 10  # iterative_scan: el filtro no deja menos de k
    assert {h.manual_id for h in hits} == {target.id}
    assert all(-1 <= h.puntaje <= 1 for h in hits)


def test_reemplazar_fragmentos_y_borrado_en_cascada(conn):
    manual, fragments, embedder = add_manual(conn, "ZX-04", [(1, "A", "first text")])
    fragments.replace_for_manual(
        manual.id,
        [Chunk(2, "B", "second text", 3), Chunk(3, "C", "third text", 3)],
        embedder.embed_passages(["second text", "third text"]),
        "fake-embedder",
    )
    assert fragments.count_for_manual(manual.id) == 2

    ManualRepository(conn).delete(manual.id)

    assert fragments.count_for_manual(manual.id) == 0


def test_manuales_por_indexar_detecta_cambio_de_modelo(conn):
    manual, fragments, _ = add_manual(conn, "ZX-05", [(1, "A", "some text")])

    assert manual.id not in fragments.manuals_to_index("fake-embedder")
    assert manual.id in fragments.manuals_to_index("otro-modelo")
