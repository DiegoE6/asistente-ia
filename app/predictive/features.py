"""Variables y etiqueta del modelo de riesgo de falla (fase 12).

El MISMO código arma las variables para entrenar y para predecir: así no hay diferencias entre
lo que vio el modelo al aprender y lo que ve en producción.

Regla de oro contra la fuga de datos: la fila (equipo, día t) solo usa lecturas con fecha <= t
y órdenes abiertas a más tardar el día t. La etiqueta mira estrictamente hacia adelante:
¿se abre una correctiva entre t+1 y t+14? (`tests/test_risk_features.py` lo comprueba alterando
todo lo posterior a t).

Los días se manejan como enteros (días desde 1970-01-01) para que las búsquedas sean rápidas
con NumPy (`searchsorted` busca en un arreglo ordenado dónde caería un valor).
"""

from __future__ import annotations

import sqlite3
from collections.abc import Iterator
from contextlib import contextmanager
from dataclasses import dataclass
from datetime import date
from pathlib import Path

import numpy as np
import pandas as pd

HORIZON_DAYS = 14  # etiqueta: correctiva entre t+1 y t+14
MIN_HISTORY_DAYS = 30  # una fila necesita 30 días de lecturas para sus promedios
SENSORS = ("vibracion_mm_s", "temperatura_c", "corriente_a", "presion_bar")
SENSOR_LABELS = {
    "vibracion_mm_s": "vibración",
    "temperatura_c": "temperatura",
    "corriente_a": "corriente",
    "presion_bar": "presión",
}
TIPOS = (
    "Banda transportadora",
    "Chiller",
    "Compresor",
    "Extrusora",
    "Inyectora",
    "Molino",
    "Secador",
    "Torre de enfriamiento",
)
CRITICIDAD = {"A": 3, "B": 2, "C": 1}
REQUIRED_COLUMNS = {"equipo", "fecha", "horas_operacion", *SENSORS}


class NoSensorData(Exception):
    """La base no tiene `lecturas_sensores` con las columnas esperadas."""


@dataclass
class PlantData:
    equipos: pd.DataFrame  # codigo, nombre, tipo, criticidad, fecha_instalacion
    lecturas: pd.DataFrame  # equipo, dia (int), horas_operacion, sensores
    ordenes: pd.DataFrame  # equipo, tipo, dia_apertura (int), dia_cierre (int o NaN)

    @property
    def last_day(self) -> int:
        return int(self.lecturas["dia"].max())


EPOCH = pd.Timestamp(0)


def to_day(value: date | str | pd.Timestamp) -> int:
    return (pd.Timestamp(value).normalize() - EPOCH).days


def from_day(day: int) -> date:
    return (pd.Timestamp(0) + pd.Timedelta(days=int(day))).date()


@contextmanager
def connect_ro(path: Path) -> Iterator[sqlite3.Connection]:
    """Solo lectura a nivel de SQLite (`mode=ro`): la herramienta nunca escribe en la planta.

    Es un context manager que CIERRA la conexión al salir del `with` (el `with` de una
    conexión sqlite3 normal solo hace commit/rollback y deja el archivo abierto)."""
    conn = sqlite3.connect(f"file:{path.resolve().as_posix()}?mode=ro", uri=True)
    try:
        yield conn
    finally:
        conn.close()


def has_sensor_table(conn: sqlite3.Connection) -> bool:
    columns = {row[1] for row in conn.execute("pragma table_info(lecturas_sensores)")}
    return columns >= REQUIRED_COLUMNS


def load_plant(path: Path) -> PlantData:
    with connect_ro(path) as conn:
        if not has_sensor_table(conn):
            raise NoSensorData("La base no tiene lecturas de sensores (tabla lecturas_sensores).")
        equipos = pd.read_sql_query(
            "select codigo, nombre, tipo, criticidad, fecha_instalacion from equipos", conn
        )
        lecturas = pd.read_sql_query(
            "select equipo, fecha, horas_operacion, vibracion_mm_s, temperatura_c, corriente_a,"
            " presion_bar from lecturas_sensores",
            conn,
        )
        ordenes = pd.read_sql_query(
            "select equipo, tipo, fecha_apertura, fecha_cierre from ordenes_trabajo", conn
        )
    lecturas["dia"] = _days(lecturas.pop("fecha")).astype(int)
    ordenes["dia_apertura"] = _days(ordenes.pop("fecha_apertura"))
    ordenes["dia_cierre"] = _days(ordenes.pop("fecha_cierre"))
    return PlantData(equipos=equipos, lecturas=lecturas, ordenes=ordenes)


def _days(values: pd.Series) -> pd.Series:
    """Fecha (texto) -> días desde 1970-01-01; NaN si está vacía. Restar fechas da días exactos
    sin importar la resolución interna de pandas."""
    stamps = pd.to_datetime(values, errors="coerce").dt.normalize()
    return (stamps - EPOCH).dt.days


def _rolling_slope(values: np.ndarray, window: int) -> np.ndarray:
    """Pendiente de la recta (mínimos cuadrados) de los últimos `window` días, en unidades por
    día. NaN si falta algún valor en la ventana."""
    out = np.full(len(values), np.nan)
    x = np.arange(window) - (window - 1) / 2
    denom = float((x**2).sum())
    for i in range(window - 1, len(values)):
        y = values[i - window + 1 : i + 1]
        if not np.isnan(y).any():
            out[i] = float((x * (y - y.mean())).sum() / denom)
    return out


def _days_since(event_days: np.ndarray, days: np.ndarray, cap: int = 365) -> np.ndarray:
    """Días desde el último evento con día <= t (incluye el mismo día). `cap` si no hubo."""
    idx = np.searchsorted(event_days, days, side="right") - 1
    since = np.where(idx >= 0, days - event_days[np.clip(idx, 0, None)], cap)
    return np.minimum(since, cap).astype(float)


def _count_last(event_days: np.ndarray, days: np.ndarray, window: int) -> np.ndarray:
    """Eventos con día en (t - window, t]."""
    right = np.searchsorted(event_days, days, side="right")
    left = np.searchsorted(event_days, days - window, side="right")
    return (right - left).astype(float)


def build_features(data: PlantData) -> pd.DataFrame:
    """Una fila por (equipo, día) con las variables del modelo. Solo pasado y presente."""
    frames = []
    equipos = data.equipos.set_index("codigo")
    for codigo, group in data.lecturas.groupby("equipo", sort=True):
        g = group.sort_values("dia").reset_index(drop=True)
        f = pd.DataFrame({"equipo": codigo, "dia": g["dia"].astype(int)})
        for sensor in SENSORS:
            s = g[sensor].astype(float)
            mean7 = s.rolling(7, min_periods=7).mean()
            mean30 = s.rolling(30, min_periods=30).mean()
            std30 = s.rolling(30, min_periods=30).std()
            f[f"{sensor}_media7"] = mean7
            f[f"{sensor}_media30"] = mean30
            f[f"{sensor}_desv7"] = s.rolling(7, min_periods=7).std()
            f[f"{sensor}_pend7"] = _rolling_slope(s.to_numpy(), 7) / mean30
            f[f"{sensor}_razon"] = mean7 / mean30 - 1
            f[f"{sensor}_z"] = (mean7 - mean30) / std30.replace(0, np.nan)
        f["horas_media7"] = g["horas_operacion"].rolling(7, min_periods=7).mean()

        days = f["dia"].to_numpy()
        own = data.ordenes[data.ordenes["equipo"] == codigo]
        correctivas = np.sort(own.loc[own["tipo"] == "correctiva", "dia_apertura"].to_numpy())
        preventivas = np.sort(own.loc[own["tipo"] == "preventiva", "dia_apertura"].to_numpy())
        f["dias_desde_correctiva"] = _days_since(correctivas, days)
        f["dias_desde_preventiva"] = _days_since(preventivas, days)
        f["correctivas_90d"] = _count_last(correctivas, days, 90)

        info = equipos.loc[codigo]
        installed = to_day(info["fecha_instalacion"])
        f["edad_anios"] = (days - installed) / 365.25
        f["criticidad"] = CRITICIDAD[info["criticidad"]]
        for tipo in TIPOS:
            f[f"tipo_{tipo}"] = float(info["tipo"] == tipo)
        frames.append(f)
    return pd.concat(frames, ignore_index=True)


FEATURE_PREFIX_EXCLUDED = ("equipo", "dia")


def feature_columns(features: pd.DataFrame) -> list[str]:
    """Las columnas que entran al modelo (todo menos equipo y día)."""
    return [c for c in features.columns if c not in FEATURE_PREFIX_EXCLUDED]


def build_labels(data: PlantData) -> pd.DataFrame:
    """Etiqueta por (equipo, día t):
    - `etiqueta`: 1 si se abre una correctiva con día en [t+1, t+14].
    - `con_correctiva_abierta`: el equipo tiene una correctiva abierta durante el día t (se
      excluye: ese día ya está en falla, no hay nada que predecir).
    - `etiquetable`: t+14 <= último día con datos (si no, no sabemos todavía qué pasó).
    """
    rows = []
    last = data.last_day
    for codigo, group in data.lecturas.groupby("equipo", sort=True):
        days = np.sort(group["dia"].to_numpy().astype(int))
        orders = data.ordenes
        own = orders[(orders["equipo"] == codigo) & (orders["tipo"] == "correctiva")]
        opened = np.sort(own["dia_apertura"].to_numpy().astype(int))
        nxt = np.searchsorted(opened, days, side="right")  # primera correctiva con día > t
        padded = np.append(opened, 10**9)  # centinela: "sin correctiva futura"
        next_day = padded[nxt]
        label = (next_day - days >= 1) & (next_day - days <= HORIZON_DAYS)
        open_during = np.zeros(len(days), dtype=bool)
        for start, end in zip(own["dia_apertura"], own["dia_cierre"], strict=True):
            end_day = last if pd.isna(end) else int(end)
            open_during |= (days >= int(start)) & (days <= end_day)
        rows.append(
            pd.DataFrame(
                {
                    "equipo": codigo,
                    "dia": days,
                    "etiqueta": label.astype(int),
                    "con_correctiva_abierta": open_during,
                    "etiquetable": days + HORIZON_DAYS <= last,
                }
            )
        )
    return pd.concat(rows, ignore_index=True)


def modeling_table(data: PlantData) -> pd.DataFrame:
    """Variables + etiqueta, solo filas usables para entrenar y evaluar: con 30 días de
    historia, etiqueta completa y sin correctiva abierta ese día."""
    table = build_features(data).merge(build_labels(data), on=["equipo", "dia"])
    first_day = int(data.lecturas["dia"].min())
    usable = (
        table["etiquetable"]
        & ~table["con_correctiva_abierta"]
        & (table["dia"] >= first_day + MIN_HISTORY_DAYS - 1)
    )
    return table[usable].reset_index(drop=True)
