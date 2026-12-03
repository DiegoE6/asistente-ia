"""Búsqueda: RRF, modos, filtros, rerank con sigmoide, umbral y el endpoint /buscar."""

import math
from uuid import UUID, uuid4

import pytest

from app.manuals.extract import PageText
from app.rag.chunking import Chunk
from app.rag.embeddings import sigmoid
from app.rag.repository import text_query_terms
from app.rag.search import rrf

HX90_PAGES = [
    (3, "2.1 Lockout/tagout", "Lockout tagout procedure: isolate every energy source."),
    (6, "5. Alarm codes", "E-214 main motor bearing high vibration temperature, bearing 6316-C3."),
    (8, "6.3 E-214", "Check vibration and bearing temperature, regrease the bearing."),
    (9, "6.6 E-512", "Gearbox low oil level: top up with ISO VG 220 oil."),
]
HC55_PAGES = [
    (5, "4. Preventive maintenance", "Change compressor oil every 4000 h."),
    (6, "5. Alarm codes", "E-150 high discharge temperature, dirty oil cooler."),
]


def add_manual(manual_repo, fragment_repo, embedder, equipo: str, pages) -> UUID:
    manual_id = uuid4()
    manual_repo.create(
        manual_id=manual_id,
        nombre_archivo=f"{equipo}.pdf",
        equipo_modelo=equipo,
        idioma="en",
        ruta_archivo=f"manuales/{manual_id}.pdf",
        pages=[PageText(numero_pagina=p, texto=t, requiere_ocr=False) for p, _, t in pages],
    )
    chunks = [Chunk(p, s, t, len(t) // 4) for p, s, t in pages]
    vectors = embedder.embed_passages([f"{equipo} — {s}\n{t}" for _, s, t in pages])
    fragment_repo.replace_for_manual(manual_id, chunks, vectors, embedder.model_name)
    return manual_id


@pytest.fixture
def manuals(manual_repo, fragment_repo, embedder) -> dict[str, UUID]:
    return {
        "HX-90": add_manual(manual_repo, fragment_repo, embedder, "HX-90", HX90_PAGES),
        "HC-55": add_manual(manual_repo, fragment_repo, embedder, "HC-55", HC55_PAGES),
    }


def test_rrf_con_listas_conocidas():
    a, b, c = uuid4(), uuid4(), uuid4()

    scores = rrf([[a, b, c], [c, a]])

    assert scores[a] == pytest.approx(1 / 61 + 1 / 62)
    assert scores[b] == pytest.approx(1 / 62)
    assert scores[c] == pytest.approx(1 / 63 + 1 / 61)
    assert sorted(scores, key=scores.get, reverse=True) == [a, c, b]


def test_sigmoide_del_logit():
    assert sigmoid(0) == 0.5
    assert sigmoid(-3) == pytest.approx(1 / (1 + math.exp(3)))
    assert 0 < sigmoid(-50) < sigmoid(50) <= 1


def test_terminos_de_texto_normalizan_codigos():
    terms = text_query_terms("¿Qué reviso con la E-214 y la EX 03? rodamiento 6316-C3")

    assert {"e214", "ex03", "6316c3", "reviso", "rodamiento"} <= set(terms)
    assert not {"que", "qué", "la", "con", "y"} & set(terms)


@pytest.mark.parametrize("modo", ["vector", "texto", "hibrido"])
def test_cada_modo_encuentra_la_alarma(client, manuals, modo):
    response = client.post(
        "/v1/manuales/buscar",
        json={"consulta": "alarma E-214 vibration bearing", "modo": modo, "rerank": False},
    )

    body = response.json()
    assert response.status_code == 200
    assert body["modo"] == modo
    assert body["resultados"][0]["equipo_modelo"] == "HX-90"
    assert body["resultados"][0]["pagina"] in (6, 8)


def test_hibrido_trae_puntajes_de_ambas_busquedas(client, manuals):
    body = client.post(
        "/v1/manuales/buscar",
        json={"consulta": "E-214 bearing", "modo": "hibrido", "rerank": False},
    ).json()

    top = body["resultados"][0]["puntajes"]
    assert top["vector"] is not None and top["texto"] is not None and top["rrf"] is not None
    assert top["rerank"] is None


def test_filtro_por_equipo_y_por_manual(client, manuals):
    by_model = client.post(
        "/v1/manuales/buscar",
        json={"consulta": "oil temperature", "equipo_modelo": "hc-55", "rerank": False},
    ).json()
    by_id = client.post(
        "/v1/manuales/buscar",
        json={"consulta": "oil temperature", "manual_id": str(manuals["HX-90"]), "rerank": False},
    ).json()

    assert by_model["resultados"]
    assert {r["equipo_modelo"] for r in by_model["resultados"]} == {"HC-55"}
    assert by_id["resultados"]
    assert {r["manual_id"] for r in by_id["resultados"]} == {str(manuals["HX-90"])}


def test_rerank_reordena_y_da_puntajes_de_0_a_1(client, manuals, reranker):
    body = client.post(
        "/v1/manuales/buscar",
        json={"consulta": "regrease the bearing vibration", "rerank": True, "top_k": 3},
    ).json()

    assert reranker.calls == 1
    scores = [r["puntajes"]["rerank"] for r in body["resultados"]]
    assert len(scores) == 3
    assert all(0 <= s <= 1 for s in scores)
    assert scores == sorted(scores, reverse=True)
    assert body["resultados"][0]["pagina"] == 8


def test_sin_rerank_no_se_carga_el_reranker(client, manuals, reranker):
    client.post("/v1/manuales/buscar", json={"consulta": "bearing", "rerank": False})

    assert reranker.calls == 0


def test_umbral_marca_resultados_no_relevantes(client, manuals, settings):
    settings.rag_umbral = 0.5  # sigmoide(logit) >= 0.5 => al menos 2 palabras en común

    body = client.post(
        "/v1/manuales/buscar", json={"consulta": "pintura del techo", "rerank": True}
    ).json()

    assert body["relevante"] is False


def test_top_k_fuera_de_rango_responde_422(client):
    response = client.post("/v1/manuales/buscar", json={"consulta": "x", "top_k": 50})

    assert response.status_code == 422


def test_reindexar_borra_y_recrea(client, manual_repo, fragment_repo, embedder, tmp_path):
    manual_id = add_manual(manual_repo, fragment_repo, embedder, "HX-90", HX90_PAGES)
    old_ids = {row["id"] for row in fragment_repo.for_manual(manual_id)}

    response = client.post(f"/v1/manuales/{manual_id}/reindexar")

    new_rows = fragment_repo.for_manual(manual_id)
    assert response.status_code == 200
    # El PDF no existe en disco: se fragmenta el texto guardado de cada página.
    assert response.json() == {"fragmentos": len(new_rows)} and new_rows
    assert not old_ids & {row["id"] for row in new_rows}
    assert {row["chunk"].numero_pagina for row in new_rows} == {3, 6, 8, 9}


def test_reindexar_manual_inexistente_responde_404(client):
    assert client.post(f"/v1/manuales/{uuid4()}/reindexar").status_code == 404


def test_manuales_por_indexar(manual_repo, fragment_repo, embedder):
    pending = uuid4()
    manual_repo.create(
        manual_id=pending,
        nombre_archivo="nuevo.pdf",
        equipo_modelo=None,
        idioma=None,
        ruta_archivo="manuales/nuevo.pdf",
        pages=[PageText(numero_pagina=1, texto="text", requiere_ocr=False)],
    )
    scanned_only = uuid4()
    manual_repo.create(
        manual_id=scanned_only,
        nombre_archivo="escaneado.pdf",
        equipo_modelo=None,
        idioma=None,
        ruta_archivo="manuales/escaneado.pdf",
        pages=[PageText(numero_pagina=1, texto="", requiere_ocr=True)],
    )
    indexed = add_manual(manual_repo, fragment_repo, embedder, "HX-90", HX90_PAGES)

    assert fragment_repo.manuals_to_index(embedder.model_name) == [pending]
    assert indexed in fragment_repo.manuals_to_index("otro-modelo")  # cambió el modelo
