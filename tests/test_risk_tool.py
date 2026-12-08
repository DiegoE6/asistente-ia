"""Herramienta riesgo_de_falla del agente y servicio por fuente (fase 12)."""

import shutil
from datetime import UTC, datetime
from pathlib import Path
from uuid import uuid4

import pytest

from app.agent.tools import TOOLS_BY_NAME, ToolContext, TurnState
from app.examples import EXAMPLE_PLANT
from app.integrations.diagnosis import AUTO_TOOLS
from app.predictive.predict import ONLY_EXAMPLE, RiskUnavailable
from app.predictive.service import assess_source, is_example
from app.sources.repository import Source
from tests.fake_agent import FakeDraftRepository

REPO_PLANT = Path("data/ejemplo/planta.sqlite")  # la del repo, con lecturas_sensores
TOOL = TOOLS_BY_NAME["riesgo_de_falla"]


def make_source(tipo: str, ruta: str) -> Source:
    return Source(
        id=uuid4(),
        nombre="Planta",
        tipo=tipo,
        formato_original="sqlite",
        ruta_archivo=ruta,
        tamano_bytes=1,
        num_tablas=7,
        creado_en=datetime.now(UTC),
    )


@pytest.fixture
def example_source(settings) -> Source:
    dest = settings.data_dir / EXAMPLE_PLANT
    dest.parent.mkdir(parents=True, exist_ok=True)
    shutil.copy(REPO_PLANT, dest)
    return make_source("ejemplo", EXAMPLE_PLANT)


def context(settings, source: Source) -> ToolContext:
    return ToolContext(
        settings=settings,
        source=source,
        source_path=settings.data_dir / source.ruta_archivo,
        conversation_id=uuid4(),
        user_message="¿qué equipo tiene más riesgo?",
        fragments=None,
        load_embedder=lambda: None,
        load_reranker=lambda: None,
        drafts=FakeDraftRepository(),
        state=TurnState(),
    )


def test_ranking_shows_source_and_disclaimer(settings, example_source):
    outcome = TOOL.execute({}, context(settings, example_source))

    assert not outcome.is_error
    assert "riesgo_v1" in outcome.content and "fecha de corte 2026-11-30" in outcome.content
    assert "SIMULADOS" in outcome.content
    assert outcome.content.count("Fuera de lo normal para este equipo:") == 5
    [(name, event)] = outcome.events
    assert name == "riesgo"
    assert event["version"] == "riesgo_v1" and event["fecha_corte"] == "2026-11-30"
    assert len(event["equipos"]) == 5
    assert event["total_equipos"] == 15
    assert [e["lugar"] for e in event["equipos"]] == [1, 2, 3, 4, 5]
    assert outcome.summary.startswith("ranking:")


def test_one_equipment(settings, example_source):
    outcome = TOOL.execute({"equipo": " ex-03 "}, context(settings, example_source))

    assert not outcome.is_error
    assert "EX-03" in outcome.content and "Lugar " in outcome.content
    assert [e["equipo"] for e in outcome.events[0][1]["equipos"]] == ["EX-03"]


def test_unknown_equipment_lists_codes(settings, example_source):
    outcome = TOOL.execute({"equipo": "ZZ-99"}, context(settings, example_source))

    assert outcome.is_error
    assert "EX-03" in outcome.content


def test_uploaded_database_gets_only_example_message(settings, example_source):
    """Aunque la base subida sea una copia idéntica (con lecturas_sensores), no se predice."""
    copy = settings.data_dir / "subida.sqlite"
    shutil.copy(REPO_PLANT, copy)
    uploaded = make_source("subida", "subida.sqlite")

    outcome = TOOL.execute({}, context(settings, uploaded))

    assert outcome.is_error
    assert ONLY_EXAMPLE in outcome.content
    assert not is_example(uploaded) and is_example(example_source)
    with pytest.raises(RiskUnavailable, match="planta de ejemplo"):
        assess_source(uploaded, settings.data_dir, 5)


def test_risk_is_not_in_the_automatic_alarm_flow():
    names = {t.name for t in AUTO_TOOLS}
    assert "riesgo_de_falla" not in names and "crear_borrador_orden" not in names
    assert "riesgo_de_falla" in TOOLS_BY_NAME
