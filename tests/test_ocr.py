"""Pruebas de POST /v1/manuales/{id}/ocr con el cliente falso de Claude."""

import base64
from uuid import UUID

import anthropic

from app.manuals.ocr import MAX_IMAGE_SIDE, render_page_png
from tests.conftest import make_pdf
from tests.fake_llm import api_error, make_message


def _upload(client, pages):
    data = make_pdf(pages)
    return client.post("/v1/manuales", files={"file": ("m.pdf", data)}).json()


def test_ocr_actualiza_las_paginas(client, llm, manual_repo):
    manual = _upload(client, ["Specifications of the demo machine", None, None])
    llm.messages.responses += [
        make_message("Figure 1 - Labels: DE bearing", input_tokens=2800, output_tokens=60),
        make_message("Lubrication table", input_tokens=2800, output_tokens=40),
    ]

    response = client.post(f"/v1/manuales/{manual['id']}/ocr")

    assert response.status_code == 200
    body = response.json()
    assert body["paginas_procesadas"] == [2, 3]
    assert body["paginas_pendientes"] == 0
    assert body["prompt_version"] == "ocr_v1"
    assert body["uso"]["tokens_entrada"] == 5600
    page = client.get(f"/v1/manuales/{manual['id']}/paginas/2").json()
    assert page["texto"] == "Figure 1 - Labels: DE bearing"
    assert page["requiere_ocr"] is False
    assert page["origen_texto"] == "ocr"
    assert client.get("/v1/manuales").json()[0]["paginas_sin_texto"] == 0
    # A Claude se le mandó la imagen PNG de la página.
    image = llm.messages.calls[0]["messages"][0]["content"][0]
    assert image["type"] == "image"
    assert base64.b64decode(image["source"]["data"]).startswith(b"\x89PNG")


def test_ocr_respeta_el_limite_de_paginas(client, llm, settings):
    manual = _upload(client, [None] * 7)
    llm.messages.responses += [make_message(f"page {n}") for n in range(5)]

    body = client.post(f"/v1/manuales/{manual['id']}/ocr", params={"limite": 50}).json()

    assert body["paginas_procesadas"] == [1, 2, 3, 4, 5]  # tope OCR_MAX_PAGINAS = 5
    assert body["paginas_pendientes"] == 2


def test_ocr_conserva_lo_procesado_si_falla_despues(client, llm):
    manual = _upload(client, [None, None])
    llm.messages.responses += [
        make_message("first page"),
        api_error(anthropic.OverloadedError, 529, "overloaded_error"),
    ]

    body = client.post(f"/v1/manuales/{manual['id']}/ocr").json()

    assert body["paginas_procesadas"] == [1]
    assert body["paginas_pendientes"] == 1
    assert "saturado" in body["error"]


def test_ocr_falla_en_la_primera_pagina(client, llm):
    manual = _upload(client, [None])
    llm.messages.responses.append(api_error(anthropic.RateLimitError, 429, "rate_limit_error"))

    response = client.post(f"/v1/manuales/{manual['id']}/ocr")

    assert response.status_code == 429


def test_ocr_sin_paginas_pendientes_no_llama_a_claude(client, llm):
    manual = _upload(client, ["Specifications of the demo machine"])

    body = client.post(f"/v1/manuales/{manual['id']}/ocr").json()

    assert body["paginas_procesadas"] == []
    assert body["uso"]["costo_usd"] == 0
    assert llm.messages.calls == []


def test_render_respeta_el_tamano_maximo(tmp_path):
    path = tmp_path / "m.pdf"
    path.write_bytes(make_pdf(["texto"]))

    png = render_page_png(path, 1)

    width = int.from_bytes(png[16:20], "big")  # el encabezado PNG trae ancho y alto
    height = int.from_bytes(png[20:24], "big")
    assert max(width, height) == MAX_IMAGE_SIDE


def test_subir_indexa_y_el_ocr_reindexa_con_las_paginas_nuevas(client, llm, fragment_repo):
    manual = _upload(client, ["Specifications of the demo machine", None])
    manual_id = manual["id"]
    before = fragment_repo.for_manual(UUID(manual_id))
    llm.messages.responses.append(
        make_message("| Part | Number |\n|---|---|\n| Bearing | 6316-C3 |")
    )

    body = client.post(f"/v1/manuales/{manual_id}/ocr").json()

    after = fragment_repo.for_manual(UUID(manual_id))
    assert [row["chunk"].numero_pagina for row in before] == [1]  # al subir ya se indexó
    assert body["fragmentos_indexados"] == len(after) == 2
    assert "6316-C3" in next(r["chunk"].texto for r in after if r["chunk"].numero_pagina == 2)
