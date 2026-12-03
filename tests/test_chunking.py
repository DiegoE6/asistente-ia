"""Chunking: tablas completas, página y sección correctas, traslape."""

from pathlib import Path

from app.rag.chunking import approx_tokens, chunk_pages, clean_heading
from app.rag.indexing import pdf_to_markdown

EXAMPLE_MANUAL = Path("data/ejemplo/manuales/halverd-hx-90-extruder-manual.pdf")


def table(rows: int, cell: str = "short") -> str:
    lines = ["|Code|Description|", "|---|---|"]
    lines += [f"|E-{100 + i}|{cell} {i}|" for i in range(rows)]
    return "\n".join(lines)


def test_tabla_queda_completa_en_un_fragmento():
    page = "# 5. Alarm codes\n\nAlarms are shown on the HMI.\n\n" + table(8)

    chunks = chunk_pages([(6, page)])

    assert len(chunks) == 1
    assert chunks[0].seccion == "5. Alarm codes"
    assert "E-100" in chunks[0].texto and "E-107" in chunks[0].texto


def test_tabla_no_se_parte_aunque_no_quepa_con_el_texto_anterior():
    intro = "Intro paragraph. " * 60  # ~255 tokens
    page = f"# Alarms\n\n{intro}\n\n{table(10, 'description ' * 5)}"

    chunks = chunk_pages([(1, page)], max_tokens=300)

    with_table = [c for c in chunks if "|---|" in c.texto]
    assert len(with_table) == 1
    assert "E-100" in with_table[0].texto and "E-109" in with_table[0].texto


def test_tabla_enorme_se_parte_por_filas_repitiendo_encabezado():
    page = "# Spare parts\n\n" + table(60, "a fairly long description of the part")

    chunks = chunk_pages([(11, page)], max_tokens=200)

    assert len(chunks) > 1
    for chunk in chunks:
        assert "|Code|Description|\n|---|---|" in chunk.texto
        assert chunk.tokens <= 200 + approx_tokens("# Spare parts\n\n")
    all_text = "\n".join(c.texto for c in chunks)
    assert all(f"|E-{100 + i}|" in all_text for i in range(60))  # no se pierde ninguna fila


def test_pagina_y_seccion_y_la_seccion_continua_en_la_pagina_siguiente():
    pages = [
        (8, "## **6.3 E-214 - Main motor bearing** \n\nCheck vibration first."),
        (9, "Then check the bearing temperature.\n\n## 6.5 E-410 - Main drive overcurrent\n\nOk."),
    ]

    chunks = chunk_pages(pages)

    assert [(c.numero_pagina, c.seccion) for c in chunks] == [
        (8, "6.3 E-214 - Main motor bearing"),
        (9, "6.3 E-214 - Main motor bearing"),  # la página 9 empieza sin título
        (9, "6.5 E-410 - Main drive overcurrent"),
    ]


def test_titulo_nivel_3_no_cambia_la_seccion():
    page = "## 6.1 E-101\n\n### Check in this order:\n\n- 1 Check heaters."

    chunks = chunk_pages([(7, page)])

    assert len(chunks) == 1
    assert chunks[0].seccion == "6.1 E-101"
    assert "Check in this order" in chunks[0].texto


def test_traslape_repite_el_ultimo_parrafo_corto():
    long_paragraph = "Long text about the gearbox. " * 30  # ~220 tokens
    page = f"# Gearbox\n\n{long_paragraph}\n\nShort bridge sentence.\n\n{long_paragraph}"

    chunks = chunk_pages([(3, page)], max_tokens=300)

    assert len(chunks) == 2
    assert "Short bridge sentence." in chunks[0].texto
    assert chunks[1].texto.startswith("Short bridge sentence.")


def test_pagina_sin_contenido_no_genera_fragmentos():
    assert chunk_pages([(10, ""), (11, "# Only a heading")]) == []


def test_limpia_titulos_en_markdown():
    assert clean_heading("**6.3 E-214 - Main motor** ") == "6.3 E-214 - Main motor"


def test_manual_de_ejemplo_tabla_de_alarmas_completa():
    """Con pymupdf4llm real: la tabla de alarmas de la página 6 queda en un solo fragmento."""
    markdown = pdf_to_markdown(EXAMPLE_MANUAL, [6, 8])

    chunks = chunk_pages(sorted(markdown.items()))

    alarm_table = [c for c in chunks if c.numero_pagina == 6 and "E-101" in c.texto]
    assert len(alarm_table) == 1
    assert all(code in alarm_table[0].texto for code in ("E-214", "E-305", "E-410", "E-512"))
    assert alarm_table[0].seccion == "5. Alarm codes"
    assert any(c.numero_pagina == 8 and "E-214" in (c.seccion or "") for c in chunks)
    assert not any("Page 6" in c.texto for c in chunks)  # sin pie de página
