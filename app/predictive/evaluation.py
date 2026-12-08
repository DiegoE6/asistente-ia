"""Métricas para el modelo de riesgo (fase 12), pensadas para clases desbalanceadas.

- PR-AUC (average precision): qué tan bien encuentra las fallas sin llenar de falsas alarmas.
  Es la principal: con pocos positivos, la ROC-AUC puede verse bien aunque casi todas las
  alertas sean falsas.
- Precision@k: cada día, de los k equipos con más riesgo, qué fracción sí tuvo correctiva en
  los 14 días siguientes. Es lo que vive un jefe de mantenimiento con una lista de prioridades.
- Brier: error cuadrático de la probabilidad (0 = perfecta). Mide calibración: si dice 30 %,
  ¿falla más o menos 3 de cada 10 veces?

Intervalos de confianza por **bootstrap por bloques**: los días seguidos de un mismo equipo se
parecen mucho (no son independientes), así que se remuestrean SEMANAS completas, no filas.
Remuestrear filas daría intervalos falsamente angostos.
"""

from __future__ import annotations

from dataclasses import dataclass

import numpy as np
import pandas as pd
from sklearn.metrics import (
    average_precision_score,
    brier_score_loss,
    precision_recall_curve,
    roc_auc_score,
)


def daily_precision_at_k(
    days: np.ndarray, y: np.ndarray, score: np.ndarray, k: int = 3
) -> pd.Series:
    """Precisión de los k equipos con más puntaje, por día. En empates gana el orden estable
    (el puntaje no da más información)."""
    frame = pd.DataFrame({"dia": days, "y": y, "s": score})
    top = frame.sort_values(["dia", "s"], ascending=[True, False], kind="stable")
    return top.groupby("dia").head(k).groupby("dia")["y"].mean()


def precision_at_k(days: np.ndarray, y: np.ndarray, score: np.ndarray, k: int = 3) -> float:
    """Promedio sobre los días de la precisión diaria en los k primeros."""
    daily = daily_precision_at_k(days, y, score, k)
    return float(daily.mean()) if len(daily) else float("nan")


def threshold_for_recall(y: np.ndarray, score: np.ndarray, target: float) -> float:
    """El umbral MÁS ALTO cuyo recall todavía es >= target (menos alertas para atrapar lo mismo)."""
    precision, recall, thresholds = precision_recall_curve(y, score)
    ok = [t for t, r in zip(thresholds, recall[:-1], strict=True) if r >= target]
    return float(max(ok)) if ok else float(thresholds.min())


def threshold_for_precision(y: np.ndarray, score: np.ndarray, target: float) -> float | None:
    """El umbral MÁS BAJO cuya precisión ya es >= target (atrapa lo más posible siendo confiable).
    None si ninguna parte de la curva llega a esa precisión."""
    precision, recall, thresholds = precision_recall_curve(y, score)
    ok = [
        t for t, p, r in zip(thresholds, precision[:-1], recall[:-1], strict=True)
        if p >= target and r > 0
    ]  # fmt: skip
    return float(min(ok)) if ok else None


def precision_recall_at(y: np.ndarray, score: np.ndarray, threshold: float) -> tuple[float, float]:
    flagged = score >= threshold
    tp = int((flagged & (y == 1)).sum())
    precision = tp / int(flagged.sum()) if flagged.any() else 0.0
    recall = tp / int((y == 1).sum()) if (y == 1).any() else 0.0
    return precision, recall


@dataclass
class Interval:
    valor: float
    bajo: float
    alto: float

    def as_dict(self) -> dict[str, float]:
        return {"valor": round(self.valor, 3), "ic95": [round(self.bajo, 3), round(self.alto, 3)]}


def block_bootstrap(
    days: np.ndarray,
    y: np.ndarray,
    score: np.ndarray,
    n: int = 1000,
    seed: int = 0,
) -> dict[str, Interval]:
    """IC del 95 % (percentiles) de PR-AUC y Precision@3 remuestreando semanas completas."""
    weeks = (days - days.min()) // 7
    unique = np.unique(weeks)
    by_week = {w: np.flatnonzero(weeks == w) for w in unique}
    daily = daily_precision_at_k(days, y, score)
    daily_week = (daily.index.to_numpy() - days.min()) // 7
    daily_by_week = {w: daily.to_numpy()[daily_week == w] for w in unique}
    rng = np.random.default_rng(seed)
    pr, p3 = [], []
    for _ in range(n):
        chosen = rng.choice(unique, size=len(unique), replace=True)
        idx = np.concatenate([by_week[w] for w in chosen])
        if y[idx].sum() == 0:
            continue
        pr.append(average_precision_score(y[idx], score[idx]))
        p3.append(np.concatenate([daily_by_week[w] for w in chosen]).mean())
    return {
        "pr_auc": Interval(average_precision_score(y, score), *np.percentile(pr, [2.5, 97.5])),
        "precision_at_3": Interval(precision_at_k(days, y, score), *np.percentile(p3, [2.5, 97.5])),
    }


def evaluate(
    days: np.ndarray,
    y: np.ndarray,
    score: np.ndarray,
    threshold: float,
    *,
    probabilities: bool,
    n_boot: int = 1000,
) -> dict[str, object]:
    intervals = block_bootstrap(days, y, score, n=n_boot)
    precision, recall = precision_recall_at(y, score, threshold)
    return {
        "pr_auc": intervals["pr_auc"].as_dict(),
        "roc_auc": round(float(roc_auc_score(y, score)), 3),
        "precision_at_3": intervals["precision_at_3"].as_dict(),
        "umbral": round(float(threshold), 4),
        "precision": round(precision, 3),
        "recall": round(recall, 3),
        "brier": round(float(brier_score_loss(y, score)), 4) if probabilities else None,
    }
