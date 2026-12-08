"""Genera `data/ejemplo/planta.sqlite`: historial ficticio de una planta de plásticos en Monterrey.

Uso:
    uv run python -m scripts.generar_planta_ejemplo

Con la misma semilla siempre sale el mismo archivo. Los patrones que trae a propósito (para
que el agente los descubra y las evals los verifiquen) están en `data/ejemplo/README.md`.
"""

import argparse
import random
import sqlite3
from datetime import datetime, timedelta
from pathlib import Path

from scripts.catalogo_ejemplo import ALARMS, REFACCIONES, Alarm, alarms_for

SEED = 42
DEFAULT_OUTPUT = Path("data/ejemplo/planta.sqlite")

# Dos años de historial.
START = datetime(2024, 12, 1)
END = datetime(2026, 11, 30, 23, 59)
OPEN_WINDOW = timedelta(days=7)  # las órdenes de la última semana siguen abiertas

# codigo, nombre, tipo, marca, modelo, linea, area, fecha_instalacion, criticidad
EQUIPOS = (
    (
        "EX-01",
        "Extrusora de película 1",
        "Extrusora",
        "Halverd",
        "HX-90",
        "Línea 1",
        "Extrusión",
        "2016-03-14",
        "A",
    ),
    (
        "EX-02",
        "Extrusora de película 2",
        "Extrusora",
        "Halverd",
        "HX-90",
        "Línea 1",
        "Extrusión",
        "2016-03-14",
        "A",
    ),
    (
        "EX-03",
        "Extrusora de película 3",
        "Extrusora",
        "Halverd",
        "HX-90",
        "Línea 2",
        "Extrusión",
        "2018-07-09",
        "A",
    ),
    (
        "EX-04",
        "Extrusora de película 4",
        "Extrusora",
        "Halverd",
        "HX-90",
        "Línea 2",
        "Extrusión",
        "2021-02-22",
        "A",
    ),
    (
        "IN-01",
        "Inyectora 1",
        "Inyectora",
        "Halverd",
        "HM-250",
        "Línea 3",
        "Inyección",
        "2017-05-02",
        "A",
    ),
    (
        "IN-02",
        "Inyectora 2",
        "Inyectora",
        "Halverd",
        "HM-250",
        "Línea 3",
        "Inyección",
        "2017-05-02",
        "A",
    ),
    (
        "IN-03",
        "Inyectora 3",
        "Inyectora",
        "Halverd",
        "HM-250",
        "Línea 4",
        "Inyección",
        "2019-10-21",
        "B",
    ),
    (
        "IN-04",
        "Inyectora 4",
        "Inyectora",
        "Halverd",
        "HM-250",
        "Línea 4",
        "Inyección",
        "2022-01-17",
        "B",
    ),
    (
        "CO-01",
        "Compresor de tornillo 1",
        "Compresor",
        "Halverd",
        "HC-55",
        "Servicios",
        "Cuarto de compresores",
        "2015-11-30",
        "A",
    ),
    (
        "CO-02",
        "Compresor de tornillo 2",
        "Compresor",
        "Halverd",
        "HC-55",
        "Servicios",
        "Cuarto de compresores",
        "2020-06-08",
        "B",
    ),
    (
        "CH-01",
        "Chiller de agua helada",
        "Chiller",
        "Glacira",
        "GC-40",
        "Servicios",
        "Servicios",
        "2016-01-25",
        "A",
    ),
    (
        "TE-01",
        "Torre de enfriamiento",
        "Torre de enfriamiento",
        "Torrefría",
        "TF-80",
        "Servicios",
        "Servicios",
        "2016-01-25",
        "B",
    ),
    (
        "SE-01",
        "Secador de resina",
        "Secador",
        "Secamax",
        "SD-200",
        "Línea 3",
        "Inyección",
        "2019-10-21",
        "B",
    ),
    (
        "BA-01",
        "Banda transportadora de empaque",
        "Banda transportadora",
        "Movilux",
        "BT-12",
        "Línea 1",
        "Empaque",
        "2018-04-16",
        "C",
    ),
    (
        "MO-01",
        "Molino granulador",
        "Molino",
        "Trituma",
        "TG-500",
        "Reciclado",
        "Reciclado",
        "2017-08-07",
        "C",
    ),
)

# id, nombre, turno, especialidad
TECNICOS = (
    ("TEC-01", "Juan Carlos Treviño", "matutino", "mecánico"),
    ("TEC-02", "Miguel Ángel Cantú", "matutino", "eléctrico"),
    ("TEC-03", "Rosa Elena Garza", "matutino", "mecánico"),
    ("TEC-04", "Luis Fernando Salinas", "matutino", "electromecánico"),
    ("TEC-05", "Ana Sofía Villarreal", "vespertino", "eléctrico"),
    ("TEC-06", "Jorge Alberto Martínez", "vespertino", "mecánico"),
    ("TEC-07", "Patricia Leal", "vespertino", "electromecánico"),
    ("TEC-08", "Raúl Hernández", "nocturno", "mecánico"),
    ("TEC-09", "Diana Guerra", "nocturno", "eléctrico"),
    ("TEC-10", "Óscar Rodríguez", "nocturno", "electromecánico"),
)
FAST_TECHNICIAN = "TEC-03"  # patrón: cierra órdenes en casi la mitad del tiempo

# Fallas de los equipos sin catálogo de alarmas: descripcion, causa_raiz, solucion, refacciones
GENERIC_FAILURES = {
    "Chiller": (
        (
            "Baja presión de refrigerante",
            "Fuga en conexión de la válvula de expansión",
            "Se reparó la fuga y se recargó refrigerante R-410A",
            ("REF-R410-11", "FIL-SEC-CH"),
        ),
        (
            "Ruido en bomba de agua helada",
            "Sello mecánico desgastado",
            "Se cambió el sello mecánico de la bomba",
            ("SEL-MEC-1",),
        ),
        (
            "Disparo por alta presión del condensador",
            "Condensador sucio",
            "Se lavó el condensador con químico",
            (),
        ),
    ),
    "Torre de enfriamiento": (
        (
            "Fuga en bomba de recirculación",
            "Sello mecánico dañado",
            "Se cambió el sello mecánico",
            ("SEL-MEC-1",),
        ),
        (
            "Vibración en ventilador de la torre",
            "Aspa desbalanceada",
            "Se cambió el aspa y se balanceó el ventilador",
            ("VEN-TE-ASP",),
        ),
        (
            "Incrustaciones en el relleno",
            "Dosificación de químico fuera de rango",
            "Se ajustó la dosificación y se limpió el relleno",
            ("QUI-TE-20",),
        ),
    ),
    "Secador": (
        ("Punto de rocío alto", "Desecante saturado", "Se cambió el desecante", ("DES-SE-25",)),
        (
            "No calienta el aire de proceso",
            "Resistencia tubular abierta",
            "Se cambió la resistencia del secador",
            ("RES-SE-6",),
        ),
        (
            "Alarma de filtro de aire de proceso",
            "Filtro saturado",
            "Se cambió el filtro de aire",
            ("FIL-SE-200",),
        ),
    ),
    "Banda transportadora": (
        (
            "Banda desalineada",
            "Rodillo de retorno desgastado",
            "Se cambió el rodillo y se alineó la banda",
            ("RAS-BA-12",),
        ),
        (
            "Banda rota",
            "Desgaste por fricción con la guarda",
            "Se cambió un tramo de banda",
            ("BAN-TR-600",),
        ),
        (
            "Motor de la banda se dispara",
            "Relevador térmico dañado",
            "Se cambió el relevador térmico",
            ("REL-TERM-25",),
        ),
    ),
    "Molino": (
        (
            "Molino atascado",
            "Cuchillas desafiladas",
            "Se cambiaron las cuchillas y se ajustó la holgura",
            ("CUC-MO-500",),
        ),
        (
            "Criba rota",
            "Material metálico en el alimento",
            "Se cambió la criba de 8 mm",
            ("CRI-MO-8",),
        ),
        (
            "Bandas en V patinando",
            "Bandas desgastadas",
            "Se cambiaron las bandas en V",
            ("BAN-B68",),
        ),
    ),
}

# Preventivo por tipo de equipo: descripcion y consumibles que a veces se usan
PREVENTIVE = {
    "Extrusora": (
        "Preventivo: lubricación de rodamientos del motor principal, revisión de resistencias"
        " y termopares, apriete de conexiones",
        ("GRA-EP2-400", "MAL-CP-90"),
    ),
    "Inyectora": (
        "Preventivo: revisión de fugas hidráulicas, nivel de aceite, sensores de seguridad"
        " y lubricación de rodilleras",
        ("FIL-HID-10", "GRA-EP2-400"),
    ),
    "Compresor": (
        "Preventivo: cambio de filtros de aire y aceite, revisión de drenes"
        " y temperatura de descarga",
        ("FIL-AIRE-HC55", "FIL-ACE-HC55"),
    ),
    "Chiller": (
        "Preventivo: limpieza de condensador y revisión de presiones de refrigerante",
        ("FIL-SEC-CH",),
    ),
    "Torre de enfriamiento": (
        "Preventivo: limpieza de charola, revisión de bomba y dosificación de químico",
        ("QUI-TE-20",),
    ),
    "Secador": (
        "Preventivo: cambio de filtro de aire y revisión del punto de rocío",
        ("FIL-SE-200",),
    ),
    "Banda transportadora": (
        "Preventivo: tensión y alineación de banda, lubricación de chumaceras",
        ("GRA-EP2-400",),
    ),
    "Molino": ("Preventivo: revisión de cuchillas, criba y bandas en V", ("BAN-B68",)),
}
PREVENTIVE_EVERY_MONTHS = {"A": 1, "B": 2, "C": 3}

PREDICTIVE = (
    ("Análisis de vibración en motor principal", "Valores dentro de límites"),
    ("Termografía de tablero eléctrico", "Sin puntos calientes"),
    ("Análisis de aceite", "Aceite en condición aceptable"),
)

CORRECTIVE_PER_EQUIPMENT = {"Extrusora": 14, "Inyectora": 16, "Compresor": 22}
CORRECTIVE_DEFAULT = 12
EX03_EXTRA_E214 = 40  # patrón: EX-03 falla mucho más por la alarma E-214

# Patrón: los compresores fallan más en verano (en Monterrey, de mayo a septiembre).
COMPRESSOR_MONTH_WEIGHT = {
    1: 1.0, 2: 1.0, 3: 1.0, 4: 1.5, 5: 3.0, 6: 4.5,
    7: 5.0, 8: 4.5, 9: 3.0, 10: 1.5, 11: 1.0, 12: 1.0,
}  # fmt: skip
SUMMER = {5, 6, 7, 8, 9}

SHIFT_OF_HOUR = {"matutino": range(7, 15), "vespertino": range(15, 23)}

SCHEMA = """
create table equipos (
    codigo text primary key,
    nombre text not null,
    tipo text not null,
    marca text not null,
    modelo text not null,
    linea text not null,
    area text not null,
    fecha_instalacion text not null,
    criticidad text not null check (criticidad in ('A', 'B', 'C'))
);
create table catalogo_alarmas (
    codigo text primary key,
    modelo text not null,
    descripcion text not null,
    severidad text not null check (severidad in ('alta', 'media', 'baja'))
);
create table tecnicos (
    id text primary key,
    nombre text not null,
    turno text not null,
    especialidad text not null
);
create table refacciones (
    numero_parte text primary key,
    descripcion text not null,
    costo_unitario_mxn real not null,
    stock integer not null
);
create table ordenes_trabajo (
    folio text primary key,
    equipo text not null references equipos (codigo),
    tipo text not null check (tipo in ('correctiva', 'preventiva', 'predictiva')),
    descripcion text not null,
    codigo_alarma text references catalogo_alarmas (codigo),
    tecnico text not null references tecnicos (id),
    fecha_apertura text not null,
    fecha_cierre text,
    estado text not null check (estado in ('abierta', 'en_proceso', 'cerrada')),
    horas_paro real not null,
    causa_raiz text,
    solucion text
);
create table consumo_refacciones (
    folio text not null references ordenes_trabajo (folio),
    numero_parte text not null references refacciones (numero_parte),
    cantidad integer not null
);
"""


def _random_datetime(rng: random.Random, month_weight: dict[int, float] | None = None) -> datetime:
    """Fecha y hora al azar en el periodo; con `month_weight`, unos meses salen más que otros."""
    seconds = int((END - START).total_seconds())
    max_weight = max(month_weight.values()) if month_weight else 1.0
    while True:
        moment = START + timedelta(seconds=rng.randrange(seconds))
        if month_weight is None or rng.random() < month_weight[moment.month] / max_weight:
            return moment


def _shift(hour: int) -> str:
    for shift, hours in SHIFT_OF_HOUR.items():
        if hour in hours:
            return shift
    return "nocturno"


def _technician_for(rng: random.Random, moment: datetime) -> str:
    """Un técnico del turno en el que se abrió la orden."""
    shift = _shift(moment.hour)
    return rng.choice([tec[0] for tec in TECNICOS if tec[2] == shift])


def _close(
    rng: random.Random, opened: datetime, repair_hours: float, technician: str
) -> tuple[datetime, float]:
    """Devuelve (fecha_cierre, horas_paro). El técnico rápido repara y documenta antes."""
    fast = technician == FAST_TECHNICIAN
    repair = repair_hours * (0.55 if fast else rng.uniform(0.9, 1.2))
    paperwork = rng.uniform(0.2, 0.5) if fast else rng.uniform(0.8, 3.0)
    response = rng.uniform(0.1, 0.4) if fast else rng.uniform(0.2, 1.0)
    closed = opened + timedelta(hours=response + repair + paperwork)
    return closed.replace(microsecond=0), round(repair, 1)


def _pick_alarm(rng: random.Random, equipment: tuple, moment: datetime) -> Alarm:
    alarms = alarms_for(equipment[4])
    weights = []
    for alarm in alarms:
        weight = 1.0
        if alarm.codigo == "E-214":
            weight = 0.3  # en una extrusora normal, E-214 es rara
        if alarm.codigo == "E-150" and moment.month in SUMMER:
            weight = 5.0  # en verano domina la temperatura de descarga alta
        weights.append(weight)
    return rng.choices(alarms, weights=weights)[0]


def _repair_hours(rng: random.Random, severidad: str) -> float:
    low, high = {"alta": (4.0, 12.0), "media": (1.5, 6.0), "baja": (0.5, 2.0)}[severidad]
    return rng.uniform(low, high)


def _build_orders(rng: random.Random) -> list[dict]:
    orders: list[dict] = []

    def add(equipment, tipo, opened, descripcion, alarm, tech, repair, causa, solucion, parts):
        closed, paro = _close(rng, opened, repair, tech)
        if tipo == "predictiva":
            paro = 0.0  # la inspección se hace con el equipo trabajando
        orders.append(
            {
                "equipo": equipment[0],
                "tipo": tipo,
                "descripcion": descripcion,
                "codigo_alarma": alarm,
                "tecnico": tech,
                "apertura": opened.replace(microsecond=0),
                "cierre": closed,
                "horas_paro": paro,
                "causa_raiz": causa,
                "solucion": solucion,
                "partes": parts,
            }
        )

    for equipment in EQUIPOS:
        codigo, _, tipo_equipo, _, modelo, *_, criticidad = equipment
        has_catalog = bool(alarms_for(modelo))

        # Preventivas: cada 1, 2 o 3 meses según la criticidad, en turno matutino.
        every = PREVENTIVE_EVERY_MONTHS[criticidad]
        descripcion, consumables = PREVENTIVE[tipo_equipo]
        for month_index in range(0, 24, every):
            year = START.year + (START.month - 1 + month_index) // 12
            month = (START.month - 1 + month_index) % 12 + 1
            opened = datetime(
                year, month, rng.randint(3, 26), rng.randint(7, 9), rng.randint(0, 59)
            )
            parts = tuple(part for part in consumables if rng.random() < 0.6)
            tech = _technician_for(rng, opened)
            add(
                equipment,
                "preventiva",
                opened,
                descripcion,
                None,
                tech,
                rng.uniform(1.5, 4.0),
                None,
                "Rutina completada",
                parts,
            )

        # Correctivas.
        count = CORRECTIVE_PER_EQUIPMENT.get(tipo_equipo, CORRECTIVE_DEFAULT)
        weight = COMPRESSOR_MONTH_WEIGHT if tipo_equipo == "Compresor" else None
        for _ in range(count):
            opened = _random_datetime(rng, weight)
            tech = _technician_for(rng, opened)
            if has_catalog:
                alarm = _pick_alarm(rng, equipment, opened)
                add(
                    equipment,
                    "correctiva",
                    opened,
                    f"Alarma {alarm.codigo}: {alarm.descripcion.lower()}",
                    alarm.codigo,
                    tech,
                    _repair_hours(rng, alarm.severidad),
                    alarm.causa_raiz,
                    alarm.solucion,
                    alarm.partes,
                )
            else:
                desc, causa, solucion, parts = rng.choice(GENERIC_FAILURES[tipo_equipo])
                add(
                    equipment,
                    "correctiva",
                    opened,
                    desc,
                    None,
                    tech,
                    rng.uniform(1.0, 6.0),
                    causa,
                    solucion,
                    parts,
                )

        # EX-03: rodamiento del motor principal (E-214) una y otra vez.
        if codigo == "EX-03":
            e214 = next(alarm for alarm in ALARMS if alarm.codigo == "E-214")
            for _ in range(EX03_EXTRA_E214):
                opened = _random_datetime(rng)
                tech = _technician_for(rng, opened)
                add(
                    equipment,
                    "correctiva",
                    opened,
                    f"Alarma E-214: {e214.descripcion.lower()}",
                    "E-214",
                    tech,
                    rng.uniform(6.0, 16.0),
                    e214.causa_raiz,
                    e214.solucion,
                    e214.partes,
                )

        # Predictivas: equipos críticos (A), cada 4 meses.
        if criticidad == "A":
            offset = rng.randint(0, 3)
            for month_index in range(offset, 24, 4):
                year = START.year + (START.month - 1 + month_index) // 12
                month = (START.month - 1 + month_index) % 12 + 1
                opened = datetime(year, month, rng.randint(3, 26), rng.randint(8, 13), 0)
                desc, result = rng.choice(PREDICTIVE)
                if codigo == "EX-03":
                    desc = PREDICTIVE[0][0]
                    result = (
                        "Vibración elevada en rodamiento lado acople; se recomienda seguimiento"
                    )
                add(
                    equipment,
                    "predictiva",
                    opened,
                    desc,
                    None,
                    _technician_for(rng, opened),
                    rng.uniform(0.5, 1.5),
                    None,
                    result,
                    (),
                )

    orders.sort(key=lambda order: (order["apertura"], order["equipo"]))
    return orders


def generate(output: Path, seed: int = SEED) -> dict[str, int]:
    """Crea la base en `output` (la reemplaza si existe) y devuelve las filas por tabla."""
    rng = random.Random(seed)  # generador propio con semilla fija: mismo resultado siempre
    orders = _build_orders(rng)

    output.parent.mkdir(parents=True, exist_ok=True)
    output.unlink(missing_ok=True)
    conn = sqlite3.connect(output)
    try:
        conn.executescript(SCHEMA)
        conn.executemany("insert into equipos values (?, ?, ?, ?, ?, ?, ?, ?, ?)", EQUIPOS)
        conn.executemany(
            "insert into catalogo_alarmas values (?, ?, ?, ?)",
            [(a.codigo, a.modelo, a.descripcion, a.severidad) for a in ALARMS],
        )
        conn.executemany("insert into tecnicos values (?, ?, ?, ?)", TECNICOS)
        conn.executemany("insert into refacciones values (?, ?, ?, ?)", REFACCIONES)

        sequence: dict[int, int] = {}
        for order in orders:
            year = order["apertura"].year
            sequence[year] = sequence.get(year, 0) + 1
            folio = f"OT-{year}-{sequence[year]:04d}"

            estado, cierre, causa, solucion = (
                "cerrada",
                order["cierre"],
                order["causa_raiz"],
                order["solucion"],
            )
            if order["apertura"] > END - OPEN_WINDOW:
                estado = rng.choice(("abierta", "en_proceso"))
                cierre, causa, solucion = None, None, None
            conn.execute(
                "insert into ordenes_trabajo values (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
                (
                    folio,
                    order["equipo"],
                    order["tipo"],
                    order["descripcion"],
                    order["codigo_alarma"],
                    order["tecnico"],
                    order["apertura"].isoformat(sep=" "),
                    cierre.isoformat(sep=" ") if cierre else None,
                    estado,
                    order["horas_paro"],
                    causa,
                    solucion,
                ),
            )
            for part in order["partes"]:
                quantity = rng.randint(1, 3) if part in ("GRA-EP2-400", "MAL-CP-90") else 1
                conn.execute(
                    "insert into consumo_refacciones values (?, ?, ?)", (folio, part, quantity)
                )
        conn.commit()

        tables = [
            row[0]
            for row in conn.execute(
                "select name from sqlite_master where type = 'table' order by name"
            )
        ]
        return {t: conn.execute(f'select count(*) from "{t}"').fetchone()[0] for t in tables}
    finally:
        conn.close()


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--salida", type=Path, default=DEFAULT_OUTPUT)
    parser.add_argument("--semilla", type=int, default=SEED)
    args = parser.parse_args()
    counts = generate(args.salida, args.semilla)
    print(f"Base generada en {args.salida}")
    for table, count in counts.items():
        print(f"  {table}: {count} filas")
    print(
        "Ojo: esta base ya no trae lecturas_sensores. Agrégalas con\n"
        "  uv run python -m scripts.generar_sensores_ejemplo"
        + (f" --base {args.salida}" if args.salida != DEFAULT_OUTPUT else "")
        + "\ny reentrena con scripts.entrenar_riesgo si cambió la planta."
    )


if __name__ == "__main__":
    main()
