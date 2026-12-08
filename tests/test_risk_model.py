"""Carga segura del modelo, métricas de evaluación y predicción de riesgo (fase 12)."""

import json
import logging
import shutil
import sqlite3
from pathlib import Path

import numpy as np
import pandas as pd
import pytest
from sklearn.dummy import DummyClassifier

from app.predictive import model as model_module
from app.predictive.evaluation import (
    block_bootstrap,
    precision_at_k,
    precision_recall_at,
    threshold_for_precision,
    threshold_for_recall,
)
from app.predictive.features import SENSORS
from app.predictive.model import (
    LoadedModel,
    ModelIntegrityError,
    load_verified,
    save,
    warn_if_data_changed,
)
from app.predictive.predict import (
    ONLY_EXAMPLE,
    RiskUnavailable,
    _cached_report,
    assess,
    level_for,
    sensor_factors,
)

PLANT = Path("data/ejemplo/planta.sqlite")


def saved_dummy(folder: Path) -> Path:
    estimator = DummyClassifier(strategy="prior").fit([[0], [1]], [0, 1])
    return save(estimator, {"version": "prueba_v1", "variables": ["x"]}, folder)


def test_save_and_load_roundtrip(tmp_path):
    saved_dummy(tmp_path)
    loaded = load_verified("prueba_v1", tmp_path)
    assert loaded.version == "prueba_v1"
    assert loaded.columns == ["x"]


def test_tampered_file_is_not_loaded(tmp_path, monkeypatch):
    path = saved_dummy(tmp_path)
    path.write_bytes(path.read_bytes() + b"x")
    called = []
    monkeypatch.setattr("joblib.load", lambda *a, **k: called.append(1))
    with pytest.raises(ModelIntegrityError, match="SHA-256"):
        load_verified("prueba_v1", tmp_path)
    assert not called  # nunca se deserializa un archivo alterado


def test_other_sklearn_version_fails_clearly(tmp_path):
    saved_dummy(tmp_path)
    meta = tmp_path / "prueba_v1.json"
    data = json.loads(meta.read_text("utf-8"))
    data["sklearn_version"] = "0.0.1"
    meta.write_text(json.dumps(data), "utf-8")
    with pytest.raises(ModelIntegrityError, match="scikit-learn 0.0.1"):
        load_verified("prueba_v1", tmp_path)


def test_missing_model_fails_clearly(tmp_path):
    with pytest.raises(ModelIntegrityError, match="entrenar_riesgo"):
        load_verified("no_existe", tmp_path)


def test_repo_model_loads_with_installed_sklearn():
    loaded = load_verified()
    assert loaded.version == "riesgo_v1"
    assert hasattr(loaded.estimator, "predict_proba")


def sensors_db(path: Path, value: float) -> sqlite3.Connection:
    conn = sqlite3.connect(path)
    conn.execute("create table lecturas_sensores (equipo text, fecha text, vibracion_mm_s real)")
    conn.execute("insert into lecturas_sensores values ('EX-01', '2026-01-01', ?)", (value,))
    return conn


def test_data_hash_mismatch_logs_a_warning(tmp_path, caplog):
    conn = sensors_db(tmp_path / "a.sqlite", 1.0)
    try:
        expected = model_module.sensors_sha256(conn)
        same = LoadedModel(None, {"version": "v", "datos": {"lecturas_sha256": expected}})
        other = LoadedModel(None, {"version": "v", "datos": {"lecturas_sha256": "0" * 64}})
        with caplog.at_level(logging.WARNING):
            assert warn_if_data_changed(same, conn) is False
            assert not caplog.records
            assert warn_if_data_changed(other, conn) is True
        assert "lecturas_sensores cambió" in caplog.text
    finally:
        conn.close()


def test_threshold_helpers():
    y = np.array([0, 0, 1, 1, 0, 1])
    score = np.array([0.1, 0.2, 0.3, 0.8, 0.4, 0.9])
    assert threshold_for_recall(y, score, 1.0) == pytest.approx(0.3)
    assert threshold_for_precision(y, score, 1.0) == pytest.approx(0.8)
    assert threshold_for_precision(np.array([1, 0]), np.array([0.1, 0.9]), 1.0) is None
    assert precision_recall_at(y, score, 0.35) == (pytest.approx(2 / 3), pytest.approx(2 / 3))


def test_precision_at_k_is_averaged_per_day():
    days = np.array([1, 1, 1, 1, 2, 2, 2, 2])
    y = np.array([1, 0, 0, 1, 0, 0, 0, 1])
    score = np.array([0.9, 0.8, 0.1, 0.2, 0.9, 0.8, 0.7, 0.1])
    # día 1: top-2 = [1, 0] -> 0.5; día 2: top-2 = [0, 0] -> 0
    assert precision_at_k(days, y, score, k=2) == pytest.approx(0.25)


def test_block_bootstrap_interval_contains_the_point_estimate():
    rng = np.random.default_rng(0)
    days = np.repeat(np.arange(120), 5)
    y = rng.binomial(1, 0.25, len(days))
    score = y * 0.3 + rng.uniform(0, 1, len(days))
    result = block_bootstrap(days, y, score, n=200, seed=0)
    for interval in result.values():
        assert interval.bajo <= interval.valor <= interval.alto
    again = block_bootstrap(days, y, score, n=200, seed=0)
    assert again["pr_auc"] == result["pr_auc"]  # reproducible con la misma semilla


def test_level_for_uses_validation_thresholds():
    levels = {"medio": {"umbral": 0.2}, "alto": {"umbral": 0.4}}
    assert level_for(0.1, levels) == "bajo"
    assert level_for(0.2, levels) == "medio"
    assert level_for(0.45, levels) == "alto"


@pytest.fixture(scope="module")
def report():
    return assess(PLANT, timeout_s=60)


def test_report_for_example_plant(report):
    assert report.version == "riesgo_v1"
    assert report.fecha_corte == "2026-11-30"
    assert report.horizonte_dias == 14
    assert "SIMULAD" in report.aviso.upper()
    assert len(report.equipos) == 15
    probabilities = [e.probabilidad for e in report.equipos]
    assert probabilities == sorted(probabilities, reverse=True)  # ranking
    assert all(0 <= p <= 1 for p in probabilities)
    assert {e.nivel for e in report.equipos} <= {"bajo", "medio", "alto"}
    assert all(1 <= len(e.factores) <= 3 for e in report.equipos)
    assert report.find("ex-03") is not None
    assert report.find("NO-EXISTE") is None


def test_report_is_cached_per_file_version(report):
    assert assess(PLANT, timeout_s=60) is report
    assert _cached_report.cache_info().hits >= 1


def test_database_without_sensors_is_unavailable(tmp_path):
    db = tmp_path / "otra.sqlite"
    with sqlite3.connect(db) as conn:
        conn.execute("create table equipos (codigo text)")
    with pytest.raises(RiskUnavailable, match="lecturas de sensores"):
        assess(db)


def test_only_example_message_is_explicit():
    assert "planta de ejemplo" in ONLY_EXAMPLE


def test_tampered_repo_model_makes_risk_unavailable(tmp_path, monkeypatch):
    folder = tmp_path / "artefactos"
    shutil.copytree(model_module.ARTIFACTS_DIR, folder)
    model_file = folder / "riesgo_v1.joblib"
    model_file.write_bytes(model_file.read_bytes()[:-10])
    monkeypatch.setattr(model_module, "ARTIFACTS_DIR", folder)
    model_module.get_model.cache_clear()
    copy = tmp_path / "planta.sqlite"
    shutil.copy(PLANT, copy)
    try:
        with pytest.raises(RiskUnavailable, match="no está disponible"):
            assess(copy, timeout_s=60)
    finally:
        model_module.get_model.cache_clear()


def _history(today: dict[str, float]) -> pd.DataFrame:
    """60 días casi constantes de cada variable de sensor y, al final, los valores de hoy."""
    rng = np.random.default_rng(0)
    columns = [f"{s}_{k}" for s in SENSORS for k in ("razon", "pend7")]
    frame = pd.DataFrame(rng.normal(0, 0.01, (60, len(columns))), columns=columns)
    last = {c: 0.0 for c in columns} | today
    return pd.concat([frame, pd.DataFrame([last])], ignore_index=True)


def test_sensor_factors_are_directional_with_minimum_change():
    # Fase 13: bajar vibración, temperatura o corriente no es señal de falla; la presión sí
    # cuenta en las dos direcciones; y un cambio menor a 5 % no se reporta aunque sea raro.
    history = _history(
        {
            "vibracion_mm_s_razon": -0.20,
            "temperatura_c_razon": 0.12,
            "presion_bar_razon": -0.15,
            "corriente_a_razon": 0.04,
            "corriente_a_pend7": 0.02,  # 14 % por semana: sí
        }
    )
    texts = [text for _, text in sensor_factors(history)]
    assert texts == [
        "temperatura 12 % arriba de su promedio de 30 días",
        "corriente subiendo 14 % en la última semana",
        "presión 15 % abajo de su promedio de 30 días",
    ]
