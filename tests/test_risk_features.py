"""Variables, etiqueta y datos de sensores del modelo de riesgo (fase 12), sin fuga de datos."""

from datetime import date, datetime
from pathlib import Path

import numpy as np
import pandas as pd
import pytest

from app.predictive.features import (
    HORIZON_DAYS,
    PlantData,
    build_features,
    build_labels,
    connect_ro,
    load_plant,
    modeling_table,
    to_day,
)
from scripts.entrenar_riesgo import split
from scripts.generar_sensores_ejemplo import (
    EXISTING_TABLES,
    Order,
    downtime_by_day,
    generate_readings,
)

PLANT = Path("data/ejemplo/planta.sqlite")


@pytest.fixture(scope="module")
def plant() -> PlantData:
    return load_plant(PLANT)


def perturb_after(data: PlantData, cutoff: int, seed: int = 7) -> PlantData:
    """Copia de la planta con TODO lo posterior a `cutoff` alterado: lecturas al azar, horas en
    cero (un paro largo), órdenes borradas y una correctiva nueva en t+1 con paro de 40 h."""
    rng = np.random.default_rng(seed)
    lecturas = data.lecturas.copy()
    later = lecturas["dia"] > cutoff
    for column in ("vibracion_mm_s", "temperatura_c", "corriente_a", "presion_bar"):
        lecturas.loc[later, column] = rng.uniform(0, 500, later.sum())
    lecturas.loc[later, "horas_operacion"] = 0.0
    ordenes = data.ordenes[data.ordenes["dia_apertura"] <= cutoff].copy()
    extra = pd.DataFrame(
        {
            "equipo": data.equipos["codigo"],
            "tipo": "correctiva",
            "dia_apertura": cutoff + 1,
            "dia_cierre": cutoff + 3,
        }
    )
    return PlantData(data.equipos, lecturas, pd.concat([ordenes, extra], ignore_index=True))


@pytest.mark.parametrize("cutoff_date", ["2025-06-15", "2026-03-31", "2026-11-10"])
def test_features_never_use_data_after_cutoff(plant, cutoff_date):
    """La prueba anti-fuga: alterar el futuro no cambia ninguna variable del día de corte."""
    cutoff = to_day(cutoff_date)
    original = build_features(plant)
    altered = build_features(perturb_after(plant, cutoff))
    a = original[original["dia"] == cutoff].reset_index(drop=True)
    b = altered[altered["dia"] == cutoff].reset_index(drop=True)
    assert len(a) == 15
    pd.testing.assert_frame_equal(a, b)


def test_downtime_never_touches_the_day_before_opening():
    """El paro de una falla cuenta desde la hora en que se abrió la orden hacia adelante."""
    spread = downtime_by_day(datetime(2025, 3, 10, 0, 30), 30)
    assert spread == {date(2025, 3, 10): 23.5, date(2025, 3, 11): 6.5}
    assert downtime_by_day(datetime(2025, 3, 10, 18, 0), 2) == {date(2025, 3, 10): 2.0}


def test_generated_hours_before_a_failure_do_not_know_about_its_downtime():
    """Con y sin una orden con paro el día t+1, las horas hasta el día t son idénticas."""
    equipos = [("EX-01", "Extrusora", "A")]
    opened = datetime(2025, 3, 10, 0, 30)
    order = Order("EX-01", "preventiva", opened, 30.0, "")  # sin rampa: solo el paro
    without = generate_readings(equipos, [], seed=3, end=date(2025, 3, 20))
    with_order = generate_readings(equipos, [order], seed=3, end=date(2025, 3, 20))
    before = [i for i, row in enumerate(without) if row[1] < "2025-03-10"]
    assert [without[i][2] for i in before] == [with_order[i][2] for i in before]
    on_day = next(i for i, row in enumerate(without) if row[1] == "2025-03-10")
    assert with_order[on_day][2] < without[on_day][2]


def tiny_plant(correctivas: list[tuple[int, int | None]], n_days: int = 60) -> PlantData:
    equipos = pd.DataFrame(
        [{"codigo": "X-1", "nombre": "x", "tipo": "Molino", "criticidad": "C",
          "fecha_instalacion": "2020-01-01"}]
    )  # fmt: skip
    start = to_day("2025-01-01")
    lecturas = pd.DataFrame(
        {
            "equipo": "X-1",
            "dia": np.arange(start, start + n_days),
            "horas_operacion": 20.0,
            "vibracion_mm_s": 3.0,
            "temperatura_c": 50.0,
            "corriente_a": 40.0,
            "presion_bar": np.nan,
        }
    )
    ordenes = pd.DataFrame(
        [
            {"equipo": "X-1", "tipo": "correctiva", "dia_apertura": start + o,
             "dia_cierre": None if c is None else start + c}
            for o, c in correctivas
        ],
        columns=["equipo", "tipo", "dia_apertura", "dia_cierre"],
    )  # fmt: skip
    return PlantData(equipos, lecturas, ordenes)


def label_at(labels: pd.DataFrame, offset: int) -> pd.Series:
    return labels.iloc[offset]


def test_label_is_strictly_t_plus_1_to_t_plus_14():
    labels = build_labels(tiny_plant([(30, 30)]))
    assert label_at(labels, 29)["etiqueta"] == 1  # t+1
    assert label_at(labels, 30 - HORIZON_DAYS)["etiqueta"] == 1  # t+14
    assert label_at(labels, 30 - HORIZON_DAYS - 1)["etiqueta"] == 0  # t+15: fuera
    assert label_at(labels, 30)["etiqueta"] == 0  # la falla del mismo día no es "futuro"


def test_days_with_an_open_corrective_are_excluded():
    labels = build_labels(tiny_plant([(30, 32)]))
    assert labels["con_correctiva_abierta"].iloc[29:34].tolist() == [False, True, True, True, False]
    assert not labels["con_correctiva_abierta"].iloc[:30].any()


def test_last_days_without_complete_label_are_not_labelable():
    labels = build_labels(tiny_plant([]))
    assert labels["etiquetable"].iloc[: 60 - HORIZON_DAYS].all()
    assert not labels["etiquetable"].iloc[60 - HORIZON_DAYS :].any()


def test_modeling_table_drops_open_days_short_history_and_unlabeled(plant):
    table = modeling_table(plant)
    assert table["etiquetable"].all() and not table["con_correctiva_abierta"].any()
    assert table["dia"].min() >= plant.lecturas["dia"].min() + 29
    assert table["vibracion_mm_s_media30"].notna().all()


def test_time_split_has_a_gap_of_at_least_the_horizon(plant):
    parts = split(modeling_table(plant))
    train, valid, test = parts["entrenamiento"], parts["validacion"], parts["prueba"]
    assert train["dia"].max() + HORIZON_DAYS < valid["dia"].min()
    assert valid["dia"].max() + HORIZON_DAYS < test["dia"].min()


def test_existing_plant_tables_keep_their_rows():
    """Los evals dependen de estos conteos: el generador de sensores no los toca."""
    with connect_ro(PLANT) as conn:
        counts = {
            t: conn.execute(f"select count(*) from {t}").fetchone()[0] for t in EXISTING_TABLES
        }
        sensors = conn.execute("select count(*) from lecturas_sensores").fetchone()[0]
    assert counts == {
        "equipos": 15,
        "catalogo_alarmas": 16,
        "tecnicos": 10,
        "refacciones": 60,
        "ordenes_trabajo": 580,
        "consumo_refacciones": 649,
    }
    assert sensors == 15 * 730


def test_generator_is_reproducible():
    equipos = [("EX-01", "Extrusora", "A"), ("SE-01", "Secador", "B")]
    order = Order("EX-01", "correctiva", datetime(2025, 2, 1, 9), 4.0, "Vibración en rodamiento")
    end = date(2025, 3, 1)
    first = generate_readings(equipos, [order], seed=11, end=end)
    assert first == generate_readings(equipos, [order], seed=11, end=end)
    assert first != generate_readings(equipos, [order], seed=12, end=end)
