"""Pruebas contra la API real de Anthropic. Cuestan dinero (centavos) y el CI nunca las corre.

Se corren solo a mano: `uv run pytest -m live -s` (`-s` muestra el costo de cada una).
Usan la clave de `.env`; si no hay clave, se saltan.
"""

import json
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from app.config import Settings, get_settings
from app.llm.client import get_llm_client
from app.llm.reports import ReportRequest, structure_report
from app.main import app
from app.manuals.ocr import render_page_png, transcribe_page

pytestmark = pytest.mark.live

EXAMPLE_MANUAL = Path("data/ejemplo/manuales/halverd-hx-90-extruder-manual.pdf")
SCANNED_PAGE = 10  # la página escaneada (sin texto seleccionable) del manual de ejemplo


@pytest.fixture(scope="module")
def real_settings() -> Settings:
    settings = Settings()  # lee el .env real
    if not settings.ia_configurada:
        pytest.skip("Falta ANTHROPIC_API_KEY en .env")
    return settings


@pytest.fixture(scope="module")
def real_client(real_settings):
    return get_llm_client(real_settings)


def _report_cost(name: str, uso: dict) -> None:
    print(
        f"\n[live] {name}: {uso['tokens_entrada']} tokens de entrada, "
        f"{uso['tokens_salida']} de salida, ${uso['costo_usd']:.6f} USD"
    )


def test_chat_en_streaming(real_settings):
    app.dependency_overrides.clear()
    app.dependency_overrides[get_settings] = lambda: real_settings
    try:
        response = TestClient(app).post(
            "/v1/chat",
            json={
                "mensajes": [{"rol": "user", "contenido": "En una frase: ¿qué es lockout/tagout?"}]
            },
        )
    finally:
        app.dependency_overrides.clear()

    assert response.status_code == 200
    events = [
        (block.split("\n")[0].removeprefix("event: "), block.split("\n")[1])
        for block in response.text.strip().split("\n\n")
    ]
    texts = [
        json.loads(data.removeprefix("data: "))["texto"] for name, data in events if name == "texto"
    ]
    assert "".join(texts).strip()
    final = json.loads(events[-1][1].removeprefix("data: "))
    assert events[-1][0] == "uso"
    assert final["prompt_version"] == "mantenimiento_v1"
    _report_cost("chat", final["uso"])


def test_reporte_estructurado(real_settings, real_client):
    text = "la ex 03 empezó a vibrar fuerte y se botó con la alarma E-214, olía a quemado"

    result = structure_report(real_client, real_settings, ReportRequest(texto=text))

    assert result.reporte.equipo_codigo == "EX-03"
    assert result.reporte.codigo_alarma == "E-214"
    assert result.reporte.sintomas
    _report_cost("reporte", result.uso.model_dump())


def test_ocr_de_una_pagina(real_settings, real_client):
    png = render_page_png(EXAMPLE_MANUAL, SCANNED_PAGE)

    text, uso = transcribe_page(real_client, real_settings, real_settings.anthropic_model, png)

    assert len(text) > 100
    _report_cost("ocr", uso.model_dump())


def test_preguntar_cita_la_pagina_correcta_del_hx90(real_settings, real_client):
    """Usa Postgres, los modelos reales y Claude: la respuesta debe citar el HX-90, pág. 6 u 8."""
    from app.db import connect
    from app.manuals.repository import ManualRepository
    from app.migrations import apply_migrations
    from app.rag.answer import AskRequest, ask
    from app.rag.embeddings import load_embedder, load_reranker
    from app.rag.indexing import index_pending
    from app.rag.repository import FragmentRepository

    embedder = load_embedder(real_settings.embeddings_modelo, real_settings.embeddings_cache_dir)
    reranker = load_reranker(real_settings.reranker_modelo, real_settings.embeddings_cache_dir)
    with connect() as conn:
        apply_migrations(conn)
        index_pending(
            real_settings, ManualRepository(conn), FragmentRepository(conn), lambda: embedder
        )
    with connect() as conn:
        result = ask(
            real_client,
            real_settings,
            FragmentRepository(conn),
            embedder,
            lambda: reranker,
            AskRequest(pregunta="¿Qué reviso primero con la alarma E-214?"),
        )

    print(f"\n[live] respuesta: {result.respuesta}")
    print(f"[live] citas: {[(c.manual, c.pagina) for c in result.citas]}")
    assert result.encontrado
    assert any(
        c.manual.startswith("halverd-hx-90") and c.pagina in (6, 8) for c in result.citas
    )
    _report_cost("preguntar", result.uso.model_dump())
