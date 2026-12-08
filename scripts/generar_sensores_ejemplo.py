"""Agrega a `data/ejemplo/planta.sqlite` la tabla `lecturas_sensores` (fase 12).

    uv run python -m scripts.generar_sensores_ejemplo

Una lectura diaria agregada por equipo, del 2024-12-01 al 2026-11-30, coherente con las órdenes
que ya existen y **reproducible** (semilla fija). Se corre DESPUÉS de `generar_planta_ejemplo`
(que crea la base desde cero y borraría esta tabla).

Qué trae a propósito, para que el modelo de riesgo tenga algo real que aprender y que no sea
trivial:
- Antes de ~65 % de las correctivas, el equipo se degrada entre 3 y 20 días: sube la variable
  que corresponde a la causa (rodamiento -> vibración, aceite -> temperatura, motor ->
  corriente, hidráulica -> presión), con forma, largo y fuerza aleatorios.
- ~35 % de las correctivas llegan SIN aviso.
- Picos y rampas que NO terminan en falla (varias por equipo al año).
- Ruido diario, temporada (Monterrey se calienta en verano) y una deriva lenta que la
  preventiva corrige.
- Después de una correctiva o preventiva el equipo vuelve a su base.
- `horas_operacion` baja los días que el equipo estuvo parado: el paro cuenta desde la hora en
  que se abrió la orden HACIA ADELANTE, nunca en días anteriores (si no, el día previo a una
  falla "sabría" que viene un paro: fuga de datos).

Solo escribe la tabla nueva: DROP/CREATE/INSERT de `lecturas_sensores`. Las 6 tablas que ya
existen solo se leen, y se comprueba que sus filas no cambian (si cambian, no se guarda nada).
"""

from __future__ import annotations

import argparse
import math
import sqlite3
from dataclasses import dataclass
from datetime import date, datetime, timedelta
from pathlib import Path

import numpy as np

SEED = 1212
DEFAULT_DB = Path("data/ejemplo/planta.sqlite")
START = date(2024, 12, 1)
END = date(2026, 11, 30)
EXISTING_TABLES = (
    "equipos",
    "catalogo_alarmas",
    "tecnicos",
    "refacciones",
    "ordenes_trabajo",
    "consumo_refacciones",
)
SENSORS = ("vibracion_mm_s", "temperatura_c", "corriente_a", "presion_bar")

PRECURSOR_PROB = 0.65  # correctivas con aviso previo
FALSE_EVENTS_PER_YEAR = 5.0  # picos o rampas sin falla, por equipo

CREATE_SQL = """
create table lecturas_sensores (
    equipo text not null references equipos (codigo),
    fecha text not null,
    horas_operacion real not null,
    vibracion_mm_s real,
    temperatura_c real,
    corriente_a real,
    presion_bar real,
    primary key (equipo, fecha)
)
"""


@dataclass(frozen=True)
class Profile:
    """Valores normales de un tipo de equipo (None = ese sensor no aplica)."""

    vibracion: float
    temperatura: float
    corriente: float
    presion: float | None
    estacional: float  # °C extra en lo más caluroso del año


# Valores típicos coherentes con los manuales de ejemplo (p. ej. el HX-90 alarma a 7.1 mm/s).
PROFILES: dict[str, Profile] = {
    "Extrusora": Profile(3.0, 62.0, 180.0, 250.0, 4.0),  # rodamiento, motor, fundido
    "Inyectora": Profile(2.0, 45.0, 95.0, 140.0, 5.0),  # aceite hidráulico, presión hidráulica
    "Compresor": Profile(2.5, 82.0, 105.0, 7.5, 6.0),  # temperatura y presión de descarga
    "Chiller": Profile(1.8, 7.0, 70.0, 15.0, 0.5),  # agua de salida, presión del condensador
    "Torre de enfriamiento": Profile(2.2, 30.0, 25.0, None, 4.0),
    "Secador": Profile(1.5, 80.0, 30.0, None, 1.0),
    "Banda transportadora": Profile(1.2, 40.0, 8.0, None, 3.0),
    "Molino": Profile(4.0, 55.0, 60.0, None, 3.0),
}
BASE_HOURS = {"A": 22.0, "B": 18.0, "C": 14.0}
NOISE = {"vibracion_mm_s": 0.07, "temperatura_c": 0.02, "corriente_a": 0.03, "presion_bar": 0.025}

# Qué sensor se degrada según la causa (palabras en la descripción de la orden o la alarma).
SIGNATURES: tuple[tuple[tuple[str, ...], str, float], ...] = (
    (("vibra", "rodamiento", "desbalance", "rodillo", "banda", "aspa", "desalinea"),
     "vibracion_mm_s", 1.0),
    (("corriente", "sobrecarga", "variador", "motor"), "corriente_a", 1.0),
    (("presión", "presion", "separador", "filtro", "condensador"), "presion_bar", 1.0),
    (("baja",), "presion_bar", -1.0),
    (("temperatura", "termopar", "aceite", "roc", "calient", "incrusta"), "temperatura_c", 1.0),
)  # fmt: skip


@dataclass(frozen=True)
class Order:
    equipo: str
    tipo: str
    opened: datetime
    horas_paro: float
    texto: str  # descripción + causa + alarma, para elegir el sensor que se degrada


def day_index(day: date) -> int:
    return (day - START).days


def downtime_by_day(opened: datetime, hours: float) -> dict[date, float]:
    """Horas de paro de una orden repartidas por día, DESDE la hora en que se abrió hacia
    adelante. Un paro nunca toca un día anterior al de la apertura (sin fuga de datos)."""
    result: dict[date, float] = {}
    moment, remaining = opened, max(hours, 0.0)
    while remaining > 1e-9:
        end_of_day = datetime.combine(moment.date() + timedelta(days=1), datetime.min.time())
        chunk = min(remaining, (end_of_day - moment).total_seconds() / 3600)
        result[moment.date()] = result.get(moment.date(), 0.0) + chunk
        remaining -= chunk
        moment = end_of_day
    return result


def signature(text: str, profile: Profile, rng: np.random.Generator) -> tuple[str, float]:
    """(sensor, dirección) que se degrada antes de una falla con esta descripción."""
    lowered = text.lower()
    for words, sensor, direction in SIGNATURES:
        if any(word in lowered for word in words):
            if sensor == "presion_bar" and profile.presion is None:
                break
            if sensor == "presion_bar" and direction > 0 and "baja" in lowered:
                direction = -1.0
            return sensor, direction
    options = ["vibracion_mm_s", "temperatura_c", "corriente_a"]
    return options[int(rng.integers(len(options)))], 1.0


def relative_magnitude(sensor: str, rng: np.random.Generator) -> float:
    """Cuánto sube (relativo a la base) en el peor día de una degradación."""
    low, high = {
        "vibracion_mm_s": (0.25, 1.1),
        "temperatura_c": (0.06, 0.22),
        "corriente_a": (0.08, 0.35),
        "presion_bar": (0.08, 0.30),
    }[sensor]
    return float(rng.uniform(low, high))


def add_ramp(
    series: dict[str, np.ndarray],
    sensor: str,
    base: float,
    end: int,
    length: int,
    magnitude: float,
    shape: float,
    direction: float,
) -> None:
    """Rampa que crece hasta `end` (incluido). La forma (exponente) cambia entre casi lineal y
    "todo al final", para que no siempre avise con la misma anticipación."""
    for k in range(length):
        day = end - (length - 1 - k)
        if 0 <= day < len(series[sensor]):
            fraction = ((k + 1) / length) ** shape
            series[sensor][day] += direction * base * magnitude * fraction


def generate_readings(
    equipos: list[tuple[str, str, str]],
    orders: list[Order],
    seed: int = SEED,
    start: date = START,
    end: date = END,
) -> list[tuple]:
    """Filas (equipo, fecha, horas, vibración, temperatura, corriente, presión)."""
    rng = np.random.default_rng(seed)
    n_days = (end - start).days + 1
    days = [start + timedelta(days=i) for i in range(n_days)]
    rows: list[tuple] = []
    for codigo, tipo, criticidad in equipos:
        profile = PROFILES[tipo]
        own = sorted((o for o in orders if o.equipo == codigo), key=lambda o: o.opened)
        bases = {
            "vibracion_mm_s": profile.vibracion * rng.uniform(0.9, 1.1),
            "temperatura_c": profile.temperatura * rng.uniform(0.97, 1.03),
            "corriente_a": profile.corriente * rng.uniform(0.93, 1.07),
            "presion_bar": (profile.presion or 0.0) * rng.uniform(0.95, 1.05),
        }
        series = {s: np.zeros(n_days) for s in SENSORS}

        # Deriva lenta (desgaste) que la preventiva o la correctiva regresan a cero.
        resets = sorted({(o.opened.date() - start).days for o in own})
        drift_rate = rng.uniform(0.0008, 0.002)  # fracción por día
        last_reset = 0
        for i in range(n_days):
            if i in resets:
                last_reset = i
            series["vibracion_mm_s"][i] += bases["vibracion_mm_s"] * drift_rate * (i - last_reset)

        # Degradación antes de las correctivas (no todas avisan).
        for order in own:
            if order.tipo != "correctiva" or rng.random() >= PRECURSOR_PROB:
                continue
            sensor, direction = signature(order.texto, profile, rng)
            failure_day = (order.opened.date() - start).days
            length = int(rng.integers(3, 21))
            magnitude = relative_magnitude(sensor, rng)
            shape = float(rng.uniform(0.8, 2.5))
            # La rampa termina el día anterior a la falla: lo que pasa ese día ya es la falla.
            add_ramp(series, sensor, bases[sensor], failure_day - 1, length, magnitude, shape,
                     direction)  # fmt: skip
            # Un rodamiento que vibra también se calienta (la mitad de las veces).
            if sensor == "vibracion_mm_s" and rng.random() < 0.5:
                add_ramp(series, "temperatura_c", bases["temperatura_c"], failure_day - 1, length,
                         magnitude * 0.12, shape, 1.0)  # fmt: skip

        # Falsas alarmas: picos de 1-4 días o rampas que se resuelven solas.
        n_false = rng.poisson(FALSE_EVENTS_PER_YEAR * n_days / 365)
        for _ in range(n_false):
            sensor = ["vibracion_mm_s", "temperatura_c", "corriente_a", "presion_bar"][
                int(rng.integers(4 if profile.presion is not None else 3))
            ]
            peak = int(rng.integers(0, n_days))
            if rng.random() < 0.6:
                length, shape = int(rng.integers(1, 5)), 0.5
            else:
                length, shape = int(rng.integers(4, 15)), float(rng.uniform(0.8, 2.0))
            add_ramp(series, sensor, bases[sensor], peak, length,
                     relative_magnitude(sensor, rng) * 0.8, shape, 1.0)  # fmt: skip

        # Paros: horas de operación por día (desde la apertura de cada orden hacia adelante).
        paro = np.zeros(n_days)
        for order in own:
            for day, hours in downtime_by_day(order.opened, order.horas_paro).items():
                if start <= day <= end:
                    paro[(day - start).days] += hours

        for i, day in enumerate(days):
            season = math.sin(2 * math.pi * (day.timetuple().tm_yday - 105) / 365)  # pico en julio
            horas = BASE_HOURS[criticidad] + rng.normal(0, 0.6)
            if criticidad == "C" and day.weekday() == 6:
                horas -= 6
            horas = float(np.clip(horas - paro[i], 0, 24))
            load = 0.4 + 0.6 * horas / 24  # parado, el motor casi no jala corriente
            values = {}
            for sensor in SENSORS:
                if sensor == "presion_bar" and profile.presion is None:
                    values[sensor] = None
                    continue
                value = bases[sensor] + series[sensor][i]
                if sensor == "temperatura_c":
                    value += profile.estacional * season
                if sensor == "corriente_a":
                    value *= load
                value *= 1 + rng.normal(0, NOISE[sensor])
                values[sensor] = round(float(max(value, 0.0)), 2)
            rows.append((codigo, day.isoformat(), round(horas, 2), *values.values()))
    return rows


def read_inputs(conn: sqlite3.Connection) -> tuple[list[tuple[str, str, str]], list[Order]]:
    sql = "select codigo, tipo, criticidad from equipos order by codigo"
    equipos = conn.execute(sql).fetchall()
    orders = [
        Order(
            equipo=r[0],
            tipo=r[1],
            opened=datetime.fromisoformat(r[2]),
            horas_paro=float(r[3]),
            texto=" ".join(x for x in r[4:] if x),
        )
        for r in conn.execute(
            "select o.equipo, o.tipo, o.fecha_apertura, o.horas_paro, o.descripcion,"
            " o.causa_raiz, a.descripcion from ordenes_trabajo o"
            " left join catalogo_alarmas a on a.codigo = o.codigo_alarma order by o.fecha_apertura"
        )
    ]
    return equipos, orders


def table_counts(conn: sqlite3.Connection) -> dict[str, int]:
    return {t: conn.execute(f"select count(*) from {t}").fetchone()[0] for t in EXISTING_TABLES}


def write(db: Path, seed: int = SEED) -> dict[str, object]:
    size_before = db.stat().st_size
    conn = sqlite3.connect(db)
    try:
        before = table_counts(conn)
        equipos, orders = read_inputs(conn)
        rows = generate_readings(equipos, orders, seed)
        with conn:  # una transacción: si algo falla, no queda nada a medias
            conn.execute("drop table if exists lecturas_sensores")
            conn.execute(CREATE_SQL)
            conn.executemany("insert into lecturas_sensores values (?, ?, ?, ?, ?, ?, ?)", rows)
            after = table_counts(conn)
            if after != before:
                raise RuntimeError(f"Cambiaron las tablas existentes: {before} -> {after}")
        conn.execute("vacuum")  # compacta el archivo (va en git)
    finally:
        conn.close()
    return {
        "filas": len(rows),
        "conteos": before,
        "bytes_antes": size_before,
        "bytes_despues": db.stat().st_size,
    }


def main(argv: list[str] | None = None) -> None:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--base", type=Path, default=DEFAULT_DB)
    parser.add_argument("--semilla", type=int, default=SEED)
    args = parser.parse_args(argv)
    result = write(args.base, args.semilla)
    print(f"lecturas_sensores: {result['filas']} filas")
    print(f"Tablas existentes sin cambios: {result['conteos']}")
    before, after = result["bytes_antes"] / 1024, result["bytes_despues"] / 1024
    print(f"Tamaño: {before:.0f} KB -> {after:.0f} KB")


if __name__ == "__main__":
    main()
