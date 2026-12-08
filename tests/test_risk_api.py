"""GET /v1/riesgo (fase 12)."""

import shutil
from uuid import uuid4

import pytest

from app.examples import EXAMPLE_PLANT
from app.predictive.predict import ONLY_EXAMPLE


@pytest.fixture
def risk_plant(settings, source_repo):
    """La planta de ejemplo del repo (con lecturas_sensores) registrada como al arrancar."""
    dest = settings.data_dir / EXAMPLE_PLANT
    dest.parent.mkdir(parents=True, exist_ok=True)
    shutil.copy("data/ejemplo/planta.sqlite", dest)
    return source_repo.create(
        source_id=uuid4(),
        nombre="Planta de ejemplo",
        tipo="ejemplo",
        formato_original="sqlite",
        ruta_archivo=EXAMPLE_PLANT,
        tamano_bytes=dest.stat().st_size,
        num_tablas=7,
    )


def test_ranking(client, risk_plant):
    body = client.get("/v1/riesgo").json()

    assert body["version"] == "riesgo_v1"
    assert body["fecha_corte"] == "2026-11-30"
    assert "SIMULADOS" in body["aviso"]
    assert len(body["equipos"]) == 15
    first = body["equipos"][0]
    assert set(first) == {
        "equipo", "nombre", "tipo", "criticidad", "probabilidad", "nivel", "factores"
    }  # fmt: skip
    metrics = body["metricas"]
    assert {"pr_auc_prueba", "niveles", "comparacion_prueba", "division"} <= set(metrics)
    assert any(k.startswith("línea base") for k in metrics["comparacion_prueba"])


def test_one_equipment(client, risk_plant):
    body = client.get("/v1/riesgo", params={"equipo": "ex-03", "fuente_id": risk_plant.id}).json()
    assert [e["equipo"] for e in body["equipos"]] == ["EX-03"]
    assert client.get("/v1/riesgo", params={"equipo": "ZZ-9"}).status_code == 404


def test_uploaded_source_gets_only_example_message(client, source_repo, risk_plant, settings):
    shutil.copy("data/ejemplo/planta.sqlite", settings.data_dir / "copia.sqlite")
    uploaded = source_repo.create(
        source_id=uuid4(),
        nombre="copia.sqlite",
        tipo="subida",
        formato_original="sqlite",
        ruta_archivo="copia.sqlite",
        tamano_bytes=1,
        num_tablas=7,
    )
    response = client.get("/v1/riesgo", params={"fuente_id": uploaded.id})
    assert response.status_code == 422
    assert response.json()["detail"] == ONLY_EXAMPLE


def test_unknown_source_404(client, risk_plant):
    assert client.get("/v1/riesgo", params={"fuente_id": uuid4()}).status_code == 404


def test_example_without_sensors_503(client, plant_source):
    """La planta generada sin sensores (p. ej. tras correr solo generar_planta_ejemplo)."""
    response = client.get("/v1/riesgo")
    assert response.status_code == 503
    assert "lecturas de sensores" in response.json()["detail"]
