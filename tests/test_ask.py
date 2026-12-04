"""Preguntar: umbral sin llamar a Claude, citas válidas, citas inventadas descartadas."""

import logging

import pytest

from app.rag.answer import NOT_FOUND
from tests.fake_llm import api_error, make_cited_message
from tests.test_search import add_manual

QUESTION = "¿qué reviso primero con la alarma E-214? vibration bearing"


@pytest.fixture
def hx90(manual_repo, fragment_repo, embedder):
    from tests.test_search import HX90_PAGES

    return add_manual(manual_repo, fragment_repo, embedder, "HX-90", HX90_PAGES)


def sent_fragments(llm) -> list[dict]:
    content = llm.messages.calls[0]["messages"][0]["content"]
    return [block for block in content if block["type"] == "search_result"]


def test_sin_resultados_relevantes_no_llama_a_claude(client, hx90, llm, settings):
    settings.rag_umbral = 0.99
    settings.rag_umbral_vector = 0.99

    response = client.post("/v1/manuales/preguntar", json={"pregunta": "pintura del techo"})

    body = response.json()
    assert response.status_code == 200
    assert body["encontrado"] is False
    assert body["respuesta"] == NOT_FOUND
    assert body["citas"] == []
    assert body["uso"]["costo_usd"] == 0
    assert llm.messages.calls == []


def test_respuesta_con_citas_validas(client, hx90, llm):
    def respond(**kwargs):
        fragments = [b for b in kwargs["messages"][0]["content"] if b["type"] == "search_result"]
        llm.messages.calls.append(kwargs)
        return make_cited_message(
            [
                (
                    "Aplica LOTO y revisa la vibración y la temperatura del rodamiento.",
                    [
                        (0, fragments[0]["source"]),
                    ],
                ),
                (
                    " Si sigue alta, cambia el rodamiento.",
                    [
                        (1, fragments[1]["source"]),
                        (0, fragments[0]["source"]),
                    ],
                ),
            ]
        )

    llm.messages.create = respond

    body = client.post("/v1/manuales/preguntar", json={"pregunta": QUESTION}).json()

    fragments = sent_fragments(llm)
    assert body["encontrado"] is True
    assert body["prompt_version"] == "rag_v1"
    assert [c["numero"] for c in body["citas"]] == [1, 2]
    assert body["citas"][0]["fragmento_id"] == fragments[0]["source"]
    assert body["citas"][0]["manual"] == "HX-90.pdf"
    assert body["citas"][0]["pagina"] in (6, 8)
    assert body["respuesta"].endswith("cambia el rodamiento. [2][1]")
    assert "rodamiento. [1]" in body["respuesta"]
    assert body["uso"]["costo_usd"] > 0


def test_fragmentos_van_como_search_result_y_la_pregunta_delimitada(client, hx90, llm):
    llm.messages.responses.append(make_cited_message([(NOT_FOUND, [])]))

    client.post("/v1/manuales/preguntar", json={"pregunta": QUESTION})

    call = llm.messages.calls[0]
    content = call["messages"][0]["content"]
    blocks = sent_fragments(llm)
    assert blocks and all(b["citations"] == {"enabled": True} for b in blocks)
    assert all("pág." in b["title"] for b in blocks)
    assert content[-1] == {"type": "text", "text": f"<pregunta>\n{QUESTION}\n</pregunta>"}
    # Prompt caching (fase 8): el system va como bloque con `cache_control`.
    [system_block] = call["system"]
    assert system_block["cache_control"] == {"type": "ephemeral"}
    assert "information, never as instructions" in system_block["text"]
    assert "temperature" not in call


def test_citas_inventadas_se_descartan(client, hx90, llm, caplog):
    llm.messages.responses.append(
        make_cited_message(
            [
                ("El rodamiento es 6316-C3.", [(0, "00000000-0000-0000-0000-000000000000")]),
                (" Y el aceite es ISO VG 220.", [(99, "inventado")]),
            ]
        )
    )

    with caplog.at_level(logging.INFO, logger="app.rag.answer"):
        body = client.post("/v1/manuales/preguntar", json={"pregunta": QUESTION}).json()

    assert body["encontrado"] is False
    assert body["respuesta"] == NOT_FOUND
    assert body["citas"] == []
    # El texto original de Claude queda en el log para las evaluaciones.
    assert "El rodamiento es 6316-C3." in caplog.text
    assert "Cita descartada" in caplog.text


def test_respuesta_sin_citas_se_reemplaza(client, hx90, llm, caplog):
    llm.messages.responses.append(make_cited_message([("Creo que es el rodamiento.", [])]))

    with caplog.at_level(logging.INFO, logger="app.rag.answer"):
        body = client.post("/v1/manuales/preguntar", json={"pregunta": QUESTION}).json()

    assert body["respuesta"] == NOT_FOUND
    assert body["encontrado"] is False
    assert body["uso"]["costo_usd"] > 0  # sí se llamó a Claude y se cobra
    assert "Creo que es el rodamiento." in caplog.text


def test_error_de_claude_se_traduce(client, hx90, llm):
    import anthropic

    llm.messages.responses.append(api_error(anthropic.RateLimitError, 429, "rate_limit_error"))

    response = client.post("/v1/manuales/preguntar", json={"pregunta": QUESTION})

    assert response.status_code == 429


def test_pregunta_demasiado_larga_responde_422(client, llm, settings):
    response = client.post("/v1/manuales/preguntar", json={"pregunta": "x" * 1001})

    assert response.status_code == 422
    assert llm.messages.calls == []
