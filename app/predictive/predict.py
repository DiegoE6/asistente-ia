"""Riesgo de falla de hoy: ranking de equipos, nivel y factores (fase 12).

"Hoy" es la fecha de corte: el último día con lecturas en la base. La predicción usa las mismas
variables que el entrenamiento (`features.build_features`), en la fila de ese día.

Los factores por equipo son una explicación SENCILLA y honesta: dicen qué está más fuera de lo
normal hoy para ese equipo (contra su propio historial), en palabras de técnico. No dicen "por
qué decidió el modelo" (para eso habría que abrir los árboles; está fuera del alcance).
"""

from __future__ import annotations

import logging
from concurrent.futures import ThreadPoolExecutor
from concurrent.futures import TimeoutError as FutureTimeout
from dataclasses import asdict, dataclass, field
from functools import lru_cache
from pathlib import Path

import numpy as np
import pandas as pd

from app.predictive.features import (
    SENSOR_LABELS,
    SENSORS,
    PlantData,
    build_features,
    connect_ro,
    from_day,
    load_plant,
)
from app.predictive.model import LoadedModel, get_model, warn_if_data_changed

logger = logging.getLogger(__name__)

ONLY_EXAMPLE = "El modelo de riesgo solo está validado para la planta de ejemplo."
DISCLAIMER = (
    "Estimación de un modelo entrenado con datos SIMULADOS de la planta de ejemplo: indica"
    " prioridad de revisión, no certeza de falla."
)
LEVELS = ("bajo", "medio", "alto")


class RiskUnavailable(Exception):
    """No se puede estimar el riesgo (sin sensores, modelo inválido o tiempo agotado)."""


@dataclass
class EquipmentRisk:
    equipo: str
    nombre: str
    tipo: str
    criticidad: str
    probabilidad: float
    nivel: str
    factores: list[str] = field(default_factory=list)


@dataclass
class RiskReport:
    modelo: str
    version: str
    fecha_corte: str
    horizonte_dias: int
    aviso: str
    equipos: list[EquipmentRisk]
    metricas: dict[str, object]

    def as_dict(self) -> dict[str, object]:
        return asdict(self)

    def find(self, codigo: str) -> EquipmentRisk | None:
        code = codigo.strip().upper()
        return next((e for e in self.equipos if e.equipo == code), None)


def level_for(probability: float, levels: dict[str, dict[str, float]]) -> str:
    if probability >= levels["alto"]["umbral"]:
        return "alto"
    if probability >= levels["medio"]["umbral"]:
        return "medio"
    return "bajo"


def _typical_gap(days: np.ndarray) -> float | None:
    """Intervalo típico (mediana) entre eventos; None si hay menos de 3."""
    if len(days) < 3:
        return None
    return float(np.median(np.diff(np.sort(days))))


def _standard(history: pd.Series, value: float) -> float:
    """Qué tan lejos está `value` de lo normal de ESTE equipo, en desviaciones estándar."""
    clean = history.dropna()
    if len(clean) < 30 or pd.isna(value) or clean.std() == 0:
        return 0.0
    return float((value - clean.median()) / clean.std())


# Fase 13: solo lo que en estos equipos indica desgaste. Vibración, temperatura y corriente
# cuentan al subir (bajar no es señal de falla); la presión, en las dos direcciones.
BOTH_DIRECTIONS = {"presion_bar"}
MIN_CHANGE = 0.05  # 5 % contra su promedio de 30 días, o 5 % por semana de pendiente
MIN_SCORE = 1.5  # y 1.5 desviaciones estándar de su propio historial


def _unusual(score: float, change: float, both: bool) -> bool:
    """Pasa los dos umbrales. Si el sensor solo cuenta al subir, un valor negativo no pasa."""
    if both:
        score, change = abs(score), abs(change)
    return score >= MIN_SCORE and change >= MIN_CHANGE


def sensor_factors(history: pd.DataFrame) -> list[tuple[float, str]]:
    """Sensores fuera de lo normal hoy (la última fila), con su puntaje para ordenarlos."""
    row = history.iloc[-1]
    found: list[tuple[float, str]] = []
    for sensor in SENSORS:
        label = SENSOR_LABELS[sensor]
        both = sensor in BOTH_DIRECTIONS
        pct = float(row.get(f"{sensor}_razon", np.nan))
        score = _standard(history[f"{sensor}_razon"], pct)
        if _unusual(score, pct, both):
            direction = "arriba" if pct > 0 else "abajo"
            text = f"{label} {abs(pct) * 100:.0f} % {direction} de su promedio de 30 días"
            found.append((abs(score), text))
        slope = float(row.get(f"{sensor}_pend7", np.nan))
        score = _standard(history[f"{sensor}_pend7"], slope)
        if _unusual(score, slope * 7, both):
            verb = "subiendo" if slope > 0 else "bajando"
            text = f"{label} {verb} {abs(slope) * 700:.0f} % en la última semana"
            found.append((abs(score), text))
    return found


def factors_for(history: pd.DataFrame, data: PlantData, codigo: str, cutoff: int) -> list[str]:
    """Los 2-3 factores más fuera de lo normal hoy para este equipo, contra su propio historial
    (`history`: sus filas de variables hasta el día de corte; la última es hoy)."""
    row = history.iloc[-1]
    found = sensor_factors(history)

    orders = data.ordenes
    orders = orders[(orders["equipo"] == codigo) & (orders["dia_apertura"] <= cutoff)]
    corrective = orders.loc[orders["tipo"] == "correctiva", "dia_apertura"].to_numpy()
    preventive = orders.loc[orders["tipo"] == "preventiva", "dia_apertura"].to_numpy()
    since_corr = float(row["dias_desde_correctiva"])
    gap = _typical_gap(corrective)
    if since_corr <= 14:
        found.append((1.6, f"tuvo una correctiva hace {since_corr:.0f} días"))
    elif gap and since_corr >= 1.2 * gap:
        found.append(
            (
                since_corr / gap,
                f"{since_corr:.0f} días sin correctiva (entre sus correctivas suelen pasar"
                f" {gap:.0f})",
            )
        )
    gap = _typical_gap(preventive)
    since_prev = float(row["dias_desde_preventiva"])
    if gap and since_prev >= 1.3 * gap:
        found.append(
            (
                2.0 * (since_prev / gap - 1),
                f"{since_prev:.0f} días sin preventiva (normalmente cada {gap:.0f})",
            )
        )
    if len(corrective):
        span = max(cutoff - int(data.lecturas["dia"].min()), 90)
        average = len(corrective) * 90 / span
        recent = float(row["correctivas_90d"])
        if recent >= 2 and recent >= average + 1:
            found.append(
                (
                    (recent - average) / np.sqrt(average + 0.5),
                    f"{recent:.0f} correctivas en los últimos 90 días (su promedio es"
                    f" {average:.1f})",
                )
            )

    found.sort(key=lambda item: -item[0])
    texts = [text for _, text in found[:3]]
    return texts or [
        "ningún sensor ni dato de historial claramente fuera de lo normal: el puntaje sale de"
        " la combinación de variables"
    ]


def build_report(data: PlantData, model: LoadedModel) -> RiskReport:
    meta = model.metadata
    cutoff = data.last_day
    features = build_features(data)
    today = features[features["dia"] == cutoff].reset_index(drop=True)
    probabilities = model.estimator.predict_proba(today[model.columns])[:, 1]
    info = data.equipos.set_index("codigo")
    equipos = []
    for row, prob in zip(today.itertuples(index=False), probabilities, strict=True):
        codigo = row.equipo
        history = features[(features["equipo"] == codigo) & (features["dia"] <= cutoff)]
        equipos.append(
            EquipmentRisk(
                equipo=codigo,
                nombre=str(info.loc[codigo, "nombre"]),
                tipo=str(info.loc[codigo, "tipo"]),
                criticidad=str(info.loc[codigo, "criticidad"]),
                probabilidad=round(float(prob), 3),
                nivel=level_for(float(prob), meta["niveles"]),
                factores=factors_for(history, data, codigo, cutoff),
            )
        )
    equipos.sort(key=lambda e: (-e.probabilidad, e.equipo))
    chosen = next(iter(meta["prueba"].values()))
    return RiskReport(
        modelo=meta["modelo"],
        version=meta["version"],
        fecha_corte=str(from_day(cutoff)),
        horizonte_dias=int(meta["horizonte_dias"]),
        aviso=DISCLAIMER,
        equipos=equipos,
        metricas={
            "pr_auc_prueba": chosen["pr_auc"],
            "precision_at_3_prueba": chosen["precision_at_3"],
            "niveles": meta["niveles"],
            # Para el panel "Cómo se midió" de la interfaz: modelo contra líneas base en prueba.
            "comparacion_prueba": meta["prueba"],
            "division": meta["division"],
            "brier_referencia_constante": meta["brier_referencia_constante"],
        },
    )


@lru_cache(maxsize=4)
def _cached_report(path: str, mtime_ns: int) -> RiskReport:
    """Una predicción por versión del archivo (cambia el archivo -> se recalcula)."""
    data = load_plant(Path(path))  # sin lecturas_sensores -> NoSensorData
    model = get_model()
    with connect_ro(Path(path)) as conn:
        warn_if_data_changed(model, conn)
    return build_report(data, model)


_executor = ThreadPoolExecutor(max_workers=2, thread_name_prefix="riesgo")


def assess(path: Path, timeout_s: float = 5.0) -> RiskReport:
    """El reporte de riesgo de la base `path`, con tiempo máximo. Lanza RiskUnavailable."""
    from app.predictive.features import NoSensorData
    from app.predictive.model import ModelIntegrityError

    future = _executor.submit(_cached_report, str(path.resolve()), path.stat().st_mtime_ns)
    try:
        return future.result(timeout=timeout_s)
    except FutureTimeout as exc:
        raise RiskUnavailable(f"La estimación de riesgo tardó más de {timeout_s:.0f} s.") from exc
    except NoSensorData as exc:
        raise RiskUnavailable(str(exc)) from exc
    except ModelIntegrityError as exc:
        logger.error("Modelo de riesgo no disponible: %s", exc)
        raise RiskUnavailable(f"El modelo de riesgo no está disponible: {exc}") from exc
