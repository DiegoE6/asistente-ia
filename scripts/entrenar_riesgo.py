"""Entrena y evalúa el modelo de riesgo de falla con la planta de ejemplo (fase 12).

    uv run python -m scripts.entrenar_riesgo            # entrena, evalúa y guarda
    uv run python -m scripts.entrenar_riesgo --rapido   # 200 remuestreos (para probar)

Es reproducible (semillas fijas). Guarda en `app/predictive/artefactos/`:
- `riesgo_v1.joblib`: el modelo calibrado.
- `riesgo_v1.json`: metadatos (hash, versión de scikit-learn, variables, división, umbrales de
  nivel, métricas contra líneas base, importancia por permutación, hash de los datos).
- `riesgo_v1_metricas.md`: las mismas métricas en tablas, para leerlas en GitHub.

División POR TIEMPO, con 14 días de brecha entre conjuntos (la etiqueta de un día mira 14 días
hacia adelante: sin la brecha, el final de entrenamiento "vería" el inicio de validación):
    entrenamiento  hasta 2026-03-31
    validación     2026-04-15 .. 2026-07-31   (elegir modelo, calibrar, umbrales y niveles)
    prueba         2026-08-15 .. último día con etiqueta completa   (se mira UNA vez, al final)
"""

from __future__ import annotations

import argparse
import sys
from datetime import date
from pathlib import Path

import numpy as np
import pandas as pd
from sklearn.calibration import CalibratedClassifierCV
from sklearn.ensemble import HistGradientBoostingClassifier
from sklearn.frozen import FrozenEstimator
from sklearn.impute import SimpleImputer
from sklearn.inspection import permutation_importance
from sklearn.linear_model import LogisticRegression
from sklearn.pipeline import make_pipeline
from sklearn.preprocessing import StandardScaler

from app.predictive.evaluation import (
    evaluate,
    precision_recall_at,
    threshold_for_precision,
    threshold_for_recall,
)
from app.predictive.features import (
    HORIZON_DAYS,
    PlantData,
    connect_ro,
    feature_columns,
    from_day,
    load_plant,
    modeling_table,
    to_day,
)
from app.predictive.model import ARTIFACTS_DIR, MODEL_VERSION, save, sensors_sha256

DEFAULT_DB = Path("data/ejemplo/planta.sqlite")
TRAIN_END = date(2026, 3, 31)
VALID_START, VALID_END = date(2026, 4, 15), date(2026, 7, 31)
TEST_START = date(2026, 8, 15)
RECALL_MEDIO = 0.8  # nivel medio: atrapa ~80 % de las fallas en validación
PRECISION_ALTO = 0.6  # nivel alto: en validación, 6 de cada 10 alertas altas sí fallan
LABEL_COLUMNS = ["etiqueta", "con_correctiva_abierta", "etiquetable"]


def split(table: pd.DataFrame) -> dict[str, pd.DataFrame]:
    days = table["dia"]
    return {
        "entrenamiento": table[days <= to_day(TRAIN_END)],
        "validacion": table[(days >= to_day(VALID_START)) & (days <= to_day(VALID_END))],
        "prueba": table[days >= to_day(TEST_START)],
    }


def failure_events(data: PlantData, part: pd.DataFrame) -> int:
    """Fallas (órdenes correctivas, no filas) que caen en las ventanas de etiqueta del conjunto:
    abiertas entre el primer día + 1 y el último día + 14."""
    first, last = int(part["dia"].min()), int(part["dia"].max())
    o = data.ordenes
    mask = (o["tipo"] == "correctiva") & (o["dia_apertura"] >= first + 1)
    return int((mask & (o["dia_apertura"] <= last + HORIZON_DAYS)).sum())


def candidates() -> dict[str, object]:
    """Regresión logística (referencia lineal) y gradient boosting de árboles."""
    return {
        "regresion_logistica": make_pipeline(
            SimpleImputer(add_indicator=True),
            StandardScaler(),
            LogisticRegression(max_iter=2000, C=0.3, class_weight="balanced"),
        ),
        "gradient_boosting": HistGradientBoostingClassifier(
            max_iter=300,
            learning_rate=0.05,
            max_leaf_nodes=15,
            min_samples_leaf=40,
            l2_regularization=1.0,
            random_state=0,
        ),
    }


def baseline_scores(part: pd.DataFrame) -> dict[str, np.ndarray]:
    """Líneas base (más alto = más riesgo). No son probabilidades: no llevan Brier."""
    return {
        "regla_vibracion": part["vibracion_mm_s_razon"].fillna(0).to_numpy(),
        "dias_desde_correctiva": -part["dias_desde_correctiva"].to_numpy(),
        "correctivas_90d": part["correctivas_90d"].to_numpy(),
    }


def train(db: Path, n_boot: int) -> dict[str, object]:
    data = load_plant(db)
    table = modeling_table(data)
    columns = feature_columns(table.drop(columns=LABEL_COLUMNS))
    parts = split(table)
    train_df, valid_df, test_df = parts["entrenamiento"], parts["validacion"], parts["prueba"]
    y_train, y_valid, y_test = (p["etiqueta"].to_numpy() for p in parts.values())

    # 1. Ajustar los dos modelos con entrenamiento y elegir con validación (PR-AUC).
    fitted, valid_pr = {}, {}
    for name, model in candidates().items():
        model.fit(train_df[columns], y_train)
        fitted[name] = model
        score = model.predict_proba(valid_df[columns])[:, 1]
        valid_pr[name] = evaluate(
            valid_df["dia"].to_numpy(), y_valid, score, 0.5, probabilities=True, n_boot=50
        )["pr_auc"]["valor"]
    best_name = max(valid_pr, key=valid_pr.get)

    # 2. Calibrar el elegido con validación (Platt: una curva S sobre su puntaje). El modelo se
    #    congela (FrozenEstimator): la calibración no lo vuelve a entrenar.
    calibrated = CalibratedClassifierCV(FrozenEstimator(fitted[best_name]), method="sigmoid")
    calibrated.fit(valid_df[columns], y_valid)
    valid_prob = calibrated.predict_proba(valid_df[columns])[:, 1]

    # 3. Niveles con la curva de validación (no a ojo).
    medio = threshold_for_recall(y_valid, valid_prob, RECALL_MEDIO)
    alto = threshold_for_precision(y_valid, valid_prob, PRECISION_ALTO)
    if alto is None or alto <= medio:  # la curva no llega a esa precisión: el alto es el top 10 %
        alto = float(np.quantile(valid_prob, 0.9))
    levels = {
        "medio": {"umbral": round(medio, 4)},
        "alto": {"umbral": round(alto, 4)},
    }
    for name, threshold in (("medio", medio), ("alto", alto)):
        p, r = precision_recall_at(y_valid, valid_prob, threshold)
        levels[name].update({"precision_validacion": round(p, 3), "recall_validacion": round(r, 3)})

    # 4. Prueba: se mira una sola vez. Todos los métodos con su umbral elegido en validación
    #    para el mismo recall objetivo (comparación justa).
    test_days = test_df["dia"].to_numpy()
    results: dict[str, dict] = {}
    test_prob = calibrated.predict_proba(test_df[columns])[:, 1]
    results[f"{best_name} (calibrado, elegido)"] = evaluate(
        test_days, y_test, test_prob, medio, probabilities=True, n_boot=n_boot
    )
    for name, model in fitted.items():
        if name == best_name:
            continue
        score_v = model.predict_proba(valid_df[columns])[:, 1]
        score_t = model.predict_proba(test_df[columns])[:, 1]
        thr = threshold_for_recall(y_valid, score_v, RECALL_MEDIO)
        results[f"{name} (sin calibrar)"] = evaluate(
            test_days, y_test, score_t, thr, probabilities=True, n_boot=n_boot
        )
    valid_base = baseline_scores(valid_df)
    for name, score_t in baseline_scores(test_df).items():
        thr = threshold_for_recall(y_valid, valid_base[name], RECALL_MEDIO)
        results[f"línea base: {name}"] = evaluate(
            test_days, y_test, score_t, thr, probabilities=False, n_boot=n_boot
        )
    p_alto, r_alto = precision_recall_at(y_test, test_prob, alto)
    # Referencia de calibración: decir siempre la tasa de fallas de entrenamiento.
    constant = float(y_train.mean())
    brier_constant = float(np.mean((constant - y_test) ** 2))

    # 5. Importancia por permutación en prueba: cuánto baja el PR-AUC al revolver cada variable.
    importance = permutation_importance(
        calibrated,
        test_df[columns],
        y_test,
        scoring="average_precision",
        n_repeats=5,
        random_state=0,
    )
    ranked = sorted(
        zip(columns, importance.importances_mean, importance.importances_std, strict=True),
        key=lambda item: -item[1],
    )

    with connect_ro(db) as conn:
        data_hash = sensors_sha256(conn)
    metadata = {
        "version": MODEL_VERSION,
        "modelo": best_name,
        "variables": columns,
        "horizonte_dias": HORIZON_DAYS,
        "datos": {
            "base": db.as_posix(),
            "lecturas_sha256": data_hash,
            "primer_dia": str(from_day(int(data.lecturas["dia"].min()))),
            "ultimo_dia": str(from_day(data.last_day)),
            "simulados": True,
        },
        "division": {
            name: {
                "desde": str(from_day(int(part["dia"].min()))),
                "hasta": str(from_day(int(part["dia"].max()))),
                "filas": len(part),
                "positivos": int(part["etiqueta"].sum()),
                "tasa_positivos": round(float(part["etiqueta"].mean()), 3),
                "fallas": failure_events(data, part),
            }
            for name, part in parts.items()
        },
        "seleccion_pr_auc_validacion": {k: round(v, 3) for k, v in valid_pr.items()},
        "niveles": levels,
        "prueba": results,
        "prueba_nivel_alto": {"precision": round(p_alto, 3), "recall": round(r_alto, 3)},
        "brier_referencia_constante": round(brier_constant, 4),
        "importancia_permutacion": [
            {"variable": c, "media": round(float(m), 4), "desv": round(float(s), 4)}
            for c, m, s in ranked[:12]
        ],
        "bootstrap": {"bloque": "semana", "remuestreos": n_boot, "semilla": 0},
    }
    save(calibrated, metadata)
    (ARTIFACTS_DIR / f"{MODEL_VERSION}_metricas.md").write_text(render(metadata), "utf-8")
    return metadata


def render(meta: dict) -> str:
    """Las métricas en tablas Markdown (las genera el script; no se editan a mano)."""
    lines = [
        f"# Métricas de `{meta['version']}` (generado por scripts.entrenar_riesgo)",
        "",
        f"Datos **simulados** de la planta de ejemplo, {meta['datos']['primer_dia']} a "
        f"{meta['datos']['ultimo_dia']}. Etiqueta: correctiva entre t+1 y t+"
        f"{meta['horizonte_dias']}. Modelo elegido: `{meta['modelo']}`.",
        "",
        "## División por tiempo",
        "",
        "| Conjunto | Desde | Hasta | Filas | Positivos | Tasa | Fallas (eventos) |",
        "|---|---|---|---|---|---|---|",
    ]
    for name, d in meta["division"].items():
        lines.append(
            f"| {name} | {d['desde']} | {d['hasta']} | {d['filas']} | {d['positivos']} |"
            f" {d['tasa_positivos']} | {d['fallas']} |"
        )
    lines += [
        "",
        "## Prueba (IC 95 % por bootstrap de semanas)",
        "",
        "| Método | PR-AUC | Precision@3 | ROC-AUC | Precisión | Recall | Brier |",
        "|---|---|---|---|---|---|---|",
    ]
    for name, r in meta["prueba"].items():
        pr, p3 = r["pr_auc"], r["precision_at_3"]
        brier = "—" if r["brier"] is None else r["brier"]
        lines.append(
            f"| {name} | {pr['valor']} [{pr['ic95'][0]}, {pr['ic95'][1]}] |"
            f" {p3['valor']} [{p3['ic95'][0]}, {p3['ic95'][1]}] | {r['roc_auc']} |"
            f" {r['precision']} | {r['recall']} | {brier} |"
        )
    lines += [
        "",
        "Precisión y recall: cada método con el umbral que en validación atrapa el "
        f"{int(RECALL_MEDIO * 100)} % de las fallas. Brier de referencia (decir siempre la tasa"
        f" de fallas de entrenamiento): {meta['brier_referencia_constante']}.",
        "",
        "## Niveles (umbrales elegidos en validación)",
        "",
        "| Nivel | Probabilidad | Precisión (validación) | Recall (validación) |",
        "|---|---|---|---|",
        f"| alto | ≥ {meta['niveles']['alto']['umbral']} |"
        f" {meta['niveles']['alto']['precision_validacion']} |"
        f" {meta['niveles']['alto']['recall_validacion']} |",
        f"| medio | ≥ {meta['niveles']['medio']['umbral']} |"
        f" {meta['niveles']['medio']['precision_validacion']} |"
        f" {meta['niveles']['medio']['recall_validacion']} |",
        f"| bajo | < {meta['niveles']['medio']['umbral']} | — | — |",
        "",
        f"En prueba, el nivel alto: precisión {meta['prueba_nivel_alto']['precision']},"
        f" recall {meta['prueba_nivel_alto']['recall']}.",
        "",
        "## Importancia por permutación (prueba, caída del PR-AUC)",
        "",
        "| Variable | Media | Desv. |",
        "|---|---|---|",
    ]
    lines += [
        f"| {i['variable']} | {i['media']} | {i['desv']} |" for i in meta["importancia_permutacion"]
    ]
    return "\n".join(lines) + "\n"


def main(argv: list[str] | None = None) -> None:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--base", type=Path, default=DEFAULT_DB)
    parser.add_argument("--rapido", action="store_true", help="200 remuestreos de bootstrap")
    args = parser.parse_args(argv)
    meta = train(args.base, 200 if args.rapido else 1000)
    sys.stdout.reconfigure(encoding="utf-8")  # la consola de Windows no siempre es UTF-8
    print(render(meta))


if __name__ == "__main__":
    main()
