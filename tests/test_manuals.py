"""Pruebas de extracción de texto de PDF y de /v1/manuales."""

from pathlib import Path

import pytest

from app.manuals.extract import extract_pdf
from app.uploads import UploadError
from tests.conftest import make_pdf

EXAMPLE_EXTRUDER = Path("data/ejemplo/manuales/halverd-hx-90-extruder-manual.pdf")


def test_extrae_texto_por_pagina_y_detecta_pagina_sin_texto():
    data = make_pdf(["Alarm E-214: main motor bearing", None, "Lockout/tagout procedure"])

    extracted = extract_pdf(data)

    assert [p.numero_pagina for p in extracted.pages] == [1, 2, 3]
    assert "E-214" in extracted.pages[0].texto
    assert [p.requiere_ocr for p in extracted.pages] == [False, True, False]
    assert extracted.pages_without_text == 1


@pytest.mark.parametrize(
    ("data", "message"),
    [(b"", "vacío"), (b"no soy un pdf", "no es un PDF"), (b"%PDF-1.7 basura", "dañado")],
)
def test_pdf_invalido(data, message):
    with pytest.raises(UploadError, match=message):
        extract_pdf(data)


@pytest.mark.skipif(not EXAMPLE_EXTRUDER.exists(), reason="faltan los manuales de ejemplo")
def test_manual_de_ejemplo_tiene_una_pagina_para_ocr():
    extracted = extract_pdf(EXAMPLE_EXTRUDER.read_bytes())

    assert extracted.subject == "HX-90"
    assert 8 <= len(extracted.pages) <= 15
    assert [p.numero_pagina for p in extracted.pages if p.requiere_ocr] == [10]
    assert any("E-214" in p.texto and "6316-C3" in p.texto for p in extracted.pages)


def test_subir_manual_y_leer_pagina(client, settings):
    data = make_pdf(["Page one: specifications", None])

    response = client.post(
        "/v1/manuales",
        files={"file": ("manual extrusora.pdf", data, "application/pdf")},
        data={"equipo_modelo": "HX-90", "idioma": "en"},
    )

    assert response.status_code == 201
    manual = response.json()
    assert manual["num_paginas"] == 2
    assert manual["paginas_sin_texto"] == 1
    assert manual["equipo_modelo"] == "HX-90"
    assert (settings.data_dir / "manuales" / f"{manual['id']}.pdf").exists()

    page = client.get(f"/v1/manuales/{manual['id']}/paginas/1").json()
    assert page["texto"] == "Page one: specifications"
    assert page["requiere_ocr"] is False
    assert client.get(f"/v1/manuales/{manual['id']}/paginas/2").json()["requiere_ocr"] is True
    assert client.get(f"/v1/manuales/{manual['id']}/paginas/3").status_code == 404

    listed = client.get("/v1/manuales").json()
    assert [(m["id"], m["paginas_sin_texto"]) for m in listed] == [(manual["id"], 1)]


def test_subir_archivo_que_no_es_pdf(client):
    response = client.post("/v1/manuales", files={"file": ("manual.pdf", b"hola")})

    assert response.status_code == 400
    assert response.json()["detail"] == "El archivo no es un PDF."


def test_subir_manual_demasiado_grande(client):
    response = client.post("/v1/manuales", files={"file": ("grande.pdf", b"%PDF-" + b"0" * 2**20)})

    assert response.status_code == 413


def test_borrar_manual(client, settings):
    data = make_pdf(["Some text in the manual"])
    manual_id = client.post("/v1/manuales", files={"file": ("m.pdf", data)}).json()["id"]

    assert client.delete(f"/v1/manuales/{manual_id}").status_code == 204
    assert not (settings.data_dir / "manuales" / f"{manual_id}.pdf").exists()
    assert client.get("/v1/manuales").json() == []
    assert client.delete(f"/v1/manuales/{manual_id}").status_code == 404


def test_imagen_de_pagina_con_cache_y_se_borra_con_el_manual(client, settings):
    data = make_pdf(["Page one: specifications", "Page two"])
    manual_id = client.post("/v1/manuales", files={"file": ("m.pdf", data)}).json()["id"]

    response = client.get(f"/v1/manuales/{manual_id}/paginas/2/imagen")

    assert response.status_code == 200
    assert response.headers["content-type"] == "image/png"
    assert response.content.startswith(b"\x89PNG")
    assert "max-age" in response.headers["cache-control"]
    cached = settings.data_dir / "cache" / "paginas" / manual_id / "2.png"
    assert cached.exists()
    # La segunda vez sale de la caché: si se borra el PDF, la imagen sigue disponible.
    (settings.data_dir / "manuales" / f"{manual_id}.pdf").unlink()
    assert client.get(f"/v1/manuales/{manual_id}/paginas/2/imagen").content == response.content
    assert client.get(f"/v1/manuales/{manual_id}/paginas/1/imagen").status_code == 404
    assert client.get(f"/v1/manuales/{manual_id}/paginas/3/imagen").status_code == 404

    client.delete(f"/v1/manuales/{manual_id}")
    assert not cached.parent.exists()
