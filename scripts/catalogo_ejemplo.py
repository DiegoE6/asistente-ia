"""Catálogo compartido de la planta de ejemplo (todo ficticio).

Lo usan los dos generadores para que la base y los manuales coincidan: los mismos modelos,
los mismos códigos de alarma y los mismos números de parte.

La marca "Halverd" y los demás fabricantes son inventados; nada se copió de manuales reales.
"""

from dataclasses import dataclass, field


@dataclass(frozen=True)
class Alarm:
    codigo: str
    modelo: str
    descripcion: str  # español, para la base
    severidad: str  # alta | media | baja
    causa_raiz: str  # español, para las órdenes de trabajo
    solucion: str  # español, para las órdenes de trabajo
    title_en: str  # inglés, para el manual
    cause_en: str
    action_en: str
    checks_en: tuple[str, ...]  # pasos de troubleshooting en orden
    partes: tuple[str, ...] = field(default_factory=tuple)  # refacciones que suele consumir


@dataclass(frozen=True)
class Model:
    modelo: str
    marca: str
    tipo: str
    name_en: str
    specs_en: tuple[tuple[str, str], ...]


MARCA = "Halverd"

EXTRUDER = Model(
    modelo="HX-90",
    marca=MARCA,
    tipo="Extrusora",
    name_en="HX-90 Single-Screw Extruder",
    specs_en=(
        ("Screw diameter", "90 mm"),
        ("L/D ratio", "30:1"),
        ("Main motor", "160 kW AC, 1,780 rpm, variable frequency drive"),
        ("Gearbox", "Helical, ratio 12.5:1, ISO VG 220 oil, 38 L"),
        ("Main motor bearings", "Drive end 6316-C3, non-drive end 6314-C3"),
        ("Barrel heating zones", "6 zones, ceramic heater bands, 4.5 kW each"),
        ("Thermocouples", "Type J, 150 mm probe"),
        ("Max. melt pressure", "350 bar (alarm at 320 bar)"),
        ("Output (HDPE)", "up to 420 kg/h"),
        ("Supply voltage", "440 V, 3 phase, 60 Hz"),
    ),
)

INJECTION = Model(
    modelo="HM-250",
    marca=MARCA,
    tipo="Inyectora",
    name_en="HM-250 Hydraulic Injection Molding Machine",
    specs_en=(
        ("Clamping force", "2,500 kN"),
        ("Shot volume", "520 cm3"),
        ("Screw diameter", "55 mm"),
        ("Hydraulic pump motor", "37 kW"),
        ("Hydraulic oil", "ISO VG 46, 380 L"),
        ("Max. system pressure", "175 bar"),
        ("Oil operating temperature", "35-50 °C (alarm at 55 °C)"),
        ("Mold temperature controller", "External, 2 circuits"),
        ("Ejector stroke", "150 mm"),
        ("Supply voltage", "440 V, 3 phase, 60 Hz"),
    ),
)

COMPRESSOR = Model(
    modelo="HC-55",
    marca=MARCA,
    tipo="Compresor",
    name_en="HC-55 Oil-Injected Rotary Screw Air Compressor",
    specs_en=(
        ("Motor power", "55 kW"),
        ("Free air delivery", "9.6 m3/min at 7.5 bar"),
        ("Max. working pressure", "8.5 bar"),
        ("Compressor oil", "ISO VG 46 synthetic, 32 L"),
        ("Discharge temperature", "normal 80-95 °C, alarm at 105 °C, trip at 110 °C"),
        ("Max. ambient temperature", "46 °C"),
        ("Cooling", "Air-cooled oil and after-cooler"),
        ("Oil separator element", "Change at 0.8 bar differential or 4,000 h"),
        ("Supply voltage", "440 V, 3 phase, 60 Hz"),
    ),
)

MODELS = (EXTRUDER, INJECTION, COMPRESSOR)

ALARMS: tuple[Alarm, ...] = (
    # --- Extrusora HX-90 ----------------------------------------------------------------
    Alarm(
        codigo="E-101",
        modelo="HX-90",
        descripcion="Temperatura de zona del barril fuera de rango",
        severidad="media",
        causa_raiz="Resistencia calefactora de la zona abierta",
        solucion="Se reemplazó la resistencia calefactora y se verificó el perfil de temperatura",
        title_en="Barrel zone temperature out of range",
        cause_en="Failed heater band, loose heater connection or wrong set point.",
        action_en="Check heater current per zone; replace the failed heater band.",
        checks_en=(
            "Compare actual vs. set point temperature of every zone on the HMI.",
            "Measure heater current with a clamp meter (expected 6.0-6.8 A at 440 V).",
            "If current is 0 A, isolate the machine (LOTO) and check heater resistance "
            "(40-45 ohm).",
            "Tighten terminals; replace the heater band if open circuit.",
        ),
        partes=("RES-HX-45", "TER-CER-10"),
    ),
    Alarm(
        codigo="E-102",
        modelo="HX-90",
        descripcion="Falla de termopar (circuito abierto)",
        severidad="media",
        causa_raiz="Termopar tipo J dañado por vibración",
        solucion="Se cambió el termopar y se aseguró el cable con abrazaderas",
        title_en="Thermocouple open circuit",
        cause_en="Broken type J thermocouple or damaged extension cable.",
        action_en="Replace the thermocouple; secure the cable away from heater bands.",
        checks_en=(
            "Identify the zone shown on the HMI alarm detail.",
            "Measure thermocouple continuity at the terminal block.",
            "Inspect the extension cable for burnt or pinched sections.",
            "Replace the 150 mm type J probe and re-test the zone.",
        ),
        partes=("TC-J-150",),
    ),
    Alarm(
        codigo="E-214",
        modelo="HX-90",
        descripcion="Vibración o temperatura alta en rodamiento del motor principal",
        severidad="alta",
        causa_raiz="Desgaste del rodamiento lado acople (6316-C3) por lubricación insuficiente",
        solucion="Se reemplazó el rodamiento 6316-C3, se relubricó y se verificó la alineación",
        title_en="Main motor bearing high vibration / temperature",
        cause_en=(
            "Worn drive-end bearing (6316-C3), insufficient or contaminated grease, "
            "or coupling misalignment."
        ),
        action_en=(
            "Stop the extruder. Check vibration and bearing temperature, regrease, check "
            "alignment; replace the bearing if vibration stays above limit."
        ),
        checks_en=(
            "Read the vibration on the drive-end bearing: alarm at 7.1 mm/s RMS, "
            "trip at 11.0 mm/s RMS.",
            "Read the bearing temperature: alarm at 95 °C. Normal is below 80 °C.",
            "Check the grease: use EP2 lithium grease, 35 g every 2,000 h. Too much grease "
            "also raises the temperature.",
            "Check coupling alignment with the dial indicator: max. 0.05 mm offset.",
            "If vibration is still above 7.1 mm/s after regreasing, replace the 6316-C3 "
            "bearing (see Figure 7-1 for the location).",
            "After replacement, run at 30% speed for 15 minutes and record the vibration.",
        ),
        partes=("ROD-6316-C3", "GRA-EP2-400"),
    ),
    Alarm(
        codigo="E-305",
        modelo="HX-90",
        descripcion="Presión de fundido alta en el cabezal",
        severidad="alta",
        causa_raiz="Malla del cambiador de filtros saturada",
        solucion="Se cambió el paquete de mallas y se limpió el plato rompedor",
        title_en="High melt pressure at die head",
        cause_en="Clogged screen pack, cold die zone or contaminated resin.",
        action_en="Change the screen pack; verify die zone temperatures.",
        checks_en=(
            "Compare melt pressure before and after the screen changer.",
            "If the difference is above 80 bar, change the screen pack.",
            "Verify die zones are at set point before restarting.",
            "Inspect resin for contamination (regrind percentage).",
        ),
        partes=("MAL-CP-90",),
    ),
    Alarm(
        codigo="E-410",
        modelo="HX-90",
        descripcion="Sobrecorriente en el variador del motor principal",
        severidad="alta",
        causa_raiz="Ventilador del variador obstruido, sobrecalentamiento",
        solucion="Se limpió el disipador y se cambió el ventilador del variador",
        title_en="Main drive overcurrent",
        cause_en="Overload, cold start below process temperature or drive cooling failure.",
        action_en="Verify barrel temperatures before start; check drive fan and heatsink.",
        checks_en=(
            "Confirm all barrel zones reached set point at least 20 minutes before start.",
            "Check the drive cooling fan and clean the heatsink.",
            "Check motor current vs. nameplate (max. 265 A).",
        ),
        partes=("VEN-VFD-120",),
    ),
    Alarm(
        codigo="E-512",
        modelo="HX-90",
        descripcion="Nivel bajo de aceite en la caja reductora",
        severidad="media",
        causa_raiz="Fuga por el retén de la flecha de entrada",
        solucion="Se cambió el retén y se rellenó aceite ISO VG 220",
        title_en="Gearbox low oil level",
        cause_en="Leaking shaft seal or missed oil top-up.",
        action_en="Top up with ISO VG 220 oil; inspect the input shaft seal.",
        checks_en=(
            "Check the sight glass with the extruder stopped.",
            "Top up with ISO VG 220 gear oil.",
            "Inspect the input shaft seal for leaks; replace if needed.",
        ),
        partes=("ACE-VG220-20", "RET-HX-80"),
    ),
    # --- Inyectora HM-250 ---------------------------------------------------------------
    Alarm(
        codigo="E-120",
        modelo="HM-250",
        descripcion="Temperatura alta del aceite hidráulico",
        severidad="media",
        causa_raiz="Intercambiador de calor con incrustaciones",
        solucion="Se limpió el intercambiador y se verificó el flujo de agua helada",
        title_en="Hydraulic oil temperature high",
        cause_en="Fouled oil cooler, low chilled water flow or high ambient temperature.",
        action_en="Check chilled water flow and clean the oil cooler.",
        checks_en=(
            "Check oil temperature on the HMI (alarm at 55 °C).",
            "Check the chilled water inlet temperature (max. 18 °C) and flow.",
            "Clean the plate heat exchanger.",
        ),
        partes=("FIL-HID-10",),
    ),
    Alarm(
        codigo="E-221",
        modelo="HM-250",
        descripcion="Presión hidráulica baja",
        severidad="alta",
        causa_raiz="Filtro de succión tapado y sellos de la bomba desgastados",
        solucion="Se cambió el filtro hidráulico y el kit de sellos de la bomba",
        title_en="Low hydraulic pressure",
        cause_en="Clogged suction filter, worn pump seals or internal leak.",
        action_en="Replace the filter; check pump pressure and seals.",
        checks_en=(
            "Check the filter clogging indicator.",
            "Measure pump pressure at the test point (expected 175 bar).",
            "Inspect pump seals and hoses for leaks.",
        ),
        partes=("FIL-HID-10", "SEL-HM-KIT"),
    ),
    Alarm(
        codigo="E-330",
        modelo="HM-250",
        descripcion="Temperatura de molde fuera de rango",
        severidad="media",
        causa_raiz="Termorregulador con bomba de recirculación dañada",
        solucion="Se reparó la bomba del termorregulador y se purgó el circuito",
        title_en="Mold temperature out of range",
        cause_en="Mold temperature controller failure or blocked water circuit.",
        action_en="Check the controller pump and purge the mold circuits.",
        checks_en=(
            "Compare inlet and outlet water temperature of the mold.",
            "Check the controller pump and the circuit for air.",
            "Purge and descale the mold circuits.",
        ),
        partes=("TC-J-150",),
    ),
    Alarm(
        codigo="E-345",
        modelo="HM-250",
        descripcion="Tiempo excedido en carrera del expulsor",
        severidad="media",
        causa_raiz="Sensor de proximidad del expulsor desajustado",
        solucion="Se ajustó y reemplazó el sensor de proximidad M18",
        title_en="Ejector stroke timeout",
        cause_en="Misaligned or failed ejector proximity sensor, or stuck ejector plate.",
        action_en="Check the M18 proximity sensor and the ejector plate.",
        checks_en=(
            "Check the sensor LED while moving the ejector manually.",
            "Adjust the sensor gap to 4 mm.",
            "Replace the sensor if it does not switch.",
        ),
        partes=("SEN-PROX-M18",),
    ),
    Alarm(
        codigo="E-460",
        modelo="HM-250",
        descripcion="Puerta de seguridad abierta durante el ciclo",
        severidad="baja",
        causa_raiz="Interruptor de seguridad de la puerta desalineado",
        solucion="Se alineó el actuador y se cambió el interruptor de seguridad",
        title_en="Safety gate opened during cycle",
        cause_en="Gate opened by operator or misaligned safety switch.",
        action_en="Never bypass the switch. Align the actuator or replace the switch.",
        checks_en=(
            "Confirm the gate was not opened by the operator.",
            "Check alignment of the safety switch actuator.",
            "Replace the safety switch if contacts are worn. Never bypass it.",
        ),
        partes=("INT-SEG-PU",),
    ),
    # --- Compresor HC-55 ----------------------------------------------------------------
    Alarm(
        codigo="E-150",
        modelo="HC-55",
        descripcion="Temperatura de descarga alta",
        severidad="alta",
        causa_raiz="Enfriador de aceite sucio y temperatura ambiente alta en el cuarto",
        solucion="Se lavó el enfriador, se cambió el filtro de aceite y se mejoró la ventilación",
        title_en="High discharge temperature",
        cause_en=(
            "Dirty oil cooler, high ambient temperature in the compressor room, low oil "
            "level or failed thermostatic valve."
        ),
        action_en="Clean the cooler, check room ventilation and the oil level.",
        checks_en=(
            "Check the room temperature: max. 46 °C. Hot air must not recirculate.",
            "Clean the oil cooler fins with compressed air from the inside out.",
            "Check the oil level and change the oil filter.",
            "Check the thermostatic valve (opens at 71 °C).",
        ),
        partes=("FIL-ACE-HC55", "ACE-VG46-20"),
    ),
    Alarm(
        codigo="E-160",
        modelo="HC-55",
        descripcion="Presión diferencial alta en el separador de aceite",
        severidad="media",
        causa_raiz="Elemento separador saturado",
        solucion="Se cambió el elemento separador de aceite",
        title_en="High oil separator differential pressure",
        cause_en="Saturated separator element.",
        action_en="Replace the separator element at 0.8 bar differential.",
        checks_en=(
            "Read the differential pressure on the controller.",
            "Replace the separator element if above 0.8 bar.",
        ),
        partes=("SEP-HC55",),
    ),
    Alarm(
        codigo="E-260",
        modelo="HC-55",
        descripcion="Filtro de aire de admisión tapado",
        severidad="baja",
        causa_raiz="Filtro de aire saturado por polvo",
        solucion="Se cambió el filtro de aire de admisión",
        title_en="Air intake filter clogged",
        cause_en="Dirty intake filter.",
        action_en="Replace the air filter element.",
        checks_en=("Inspect the intake filter.", "Replace the element; do not blow it clean."),
        partes=("FIL-AIRE-HC55",),
    ),
    Alarm(
        codigo="E-270",
        modelo="HC-55",
        descripcion="Sobrecarga del motor principal",
        severidad="alta",
        causa_raiz="Contactor con contactos picados, desbalance de corriente",
        solucion="Se cambió el contactor principal y se reapretaron conexiones",
        title_en="Main motor overload",
        cause_en="Worn contactor, phase imbalance or pressure set point too high.",
        action_en="Check phase currents and the main contactor.",
        checks_en=(
            "Measure current in the three phases (max. 10% imbalance).",
            "Inspect the main contactor contacts.",
            "Check the pressure set point (max. 8.5 bar).",
        ),
        partes=("CON-95A",),
    ),
    Alarm(
        codigo="E-280",
        modelo="HC-55",
        descripcion="Falla del drenaje de condensado",
        severidad="baja",
        causa_raiz="Válvula de drenaje electrónica tapada",
        solucion="Se limpió el colador y se cambió la válvula de drenaje",
        title_en="Condensate drain failure",
        cause_en="Blocked electronic drain valve or strainer.",
        action_en="Clean the strainer; replace the drain valve if needed.",
        checks_en=("Press the drain test button.", "Clean the strainer or replace the valve."),
        partes=("VAL-DREN-12",),
    ),
)

# Refacciones: (numero_parte, descripcion, costo_unitario_mxn, stock)
REFACCIONES: tuple[tuple[str, str, float, int], ...] = (
    ("ROD-6316-C3", "Rodamiento rígido de bolas 6316-C3 (motor principal HX-90)", 4850.0, 2),
    ("ROD-6314-C3", "Rodamiento rígido de bolas 6314-C3", 3920.0, 3),
    ("ROD-6208-2RS", "Rodamiento 6208-2RS", 420.0, 12),
    ("ROD-6205-2RS", "Rodamiento 6205-2RS", 260.0, 18),
    ("ROD-UCP-208", "Chumacera de piso UCP-208", 780.0, 6),
    ("GRA-EP2-400", "Grasa de litio EP2, cartucho 400 g", 185.0, 40),
    ("ACE-VG220-20", "Aceite de engranes ISO VG 220, cubeta 20 L", 2650.0, 6),
    ("ACE-VG46-20", "Aceite sintético ISO VG 46, cubeta 20 L", 3100.0, 8),
    ("ACE-HID46-200", "Aceite hidráulico ISO VG 46, tambor 200 L", 18900.0, 2),
    ("RES-HX-45", "Resistencia calefactora cerámica 4.5 kW para barril 90 mm", 3350.0, 8),
    ("RES-HM-25", "Resistencia de banda 2.5 kW para barril 55 mm", 1980.0, 6),
    ("RES-SE-6", "Resistencia tubular 6 kW para secador", 2240.0, 3),
    ("TER-CER-10", "Terminal cerámica para resistencia (paquete 10)", 310.0, 25),
    ("TC-J-150", "Termopar tipo J, bulbo 150 mm", 540.0, 20),
    ("TC-K-100", "Termopar tipo K, bulbo 100 mm", 610.0, 10),
    ("MAL-CP-90", "Paquete de mallas para cambiador de filtros 90 mm", 890.0, 30),
    ("VEN-VFD-120", "Ventilador de enfriamiento para variador 120 mm", 1450.0, 4),
    ("RET-HX-80", "Retén de flecha de entrada reductor 80x110x12", 690.0, 5),
    ("FIL-HID-10", "Filtro hidráulico de retorno 10 micras", 1280.0, 10),
    ("SEL-HM-KIT", "Kit de sellos para bomba hidráulica HM-250", 5600.0, 2),
    ("SEN-PROX-M18", "Sensor de proximidad inductivo M18 PNP", 980.0, 8),
    ("INT-SEG-PU", "Interruptor de seguridad para puerta con actuador", 2150.0, 4),
    ("VAL-DIR-NG10", "Válvula direccional NG10 24 VDC", 9800.0, 1),
    ("MAN-HID-1", "Manguera hidráulica 1/2 in con conexiones, 1 m", 720.0, 10),
    ("FIL-ACE-HC55", "Filtro de aceite para compresor HC-55", 1150.0, 8),
    ("FIL-AIRE-HC55", "Elemento filtro de aire de admisión HC-55", 1380.0, 8),
    ("SEP-HC55", "Elemento separador de aceite HC-55", 6900.0, 2),
    ("CON-95A", "Contactor tripolar 95 A bobina 220 V", 4300.0, 2),
    ("CON-32A", "Contactor tripolar 32 A bobina 220 V", 1250.0, 5),
    ("VAL-DREN-12", "Válvula de drenaje electrónica de condensado", 3800.0, 2),
    ("FUS-63A", "Fusible ultrarrápido 63 A", 380.0, 20),
    ("FUS-10A", "Fusible de control 10 A (paquete 10)", 160.0, 15),
    ("REL-TERM-25", "Relevador térmico 18-25 A", 890.0, 4),
    ("BAN-B68", "Banda en V B-68", 310.0, 12),
    ("BAN-TR-600", "Banda transportadora PVC 600 mm (metro)", 1650.0, 20),
    ("RAS-BA-12", "Rodillo de retorno para banda BA-12", 1150.0, 6),
    ("MOT-BA-2HP", "Motorreductor 2 HP para banda", 14800.0, 1),
    ("CUC-MO-500", "Juego de cuchillas para molino TG-500", 7200.0, 2),
    ("CRI-MO-8", "Criba de 8 mm para molino TG-500", 3900.0, 2),
    ("FIL-SE-200", "Filtro de aire de proceso para secador SD-200", 1450.0, 5),
    ("DES-SE-25", "Desecante tamiz molecular, saco 25 kg", 5200.0, 2),
    ("REF-R410-11", "Refrigerante R-410A, cilindro 11.3 kg", 4700.0, 3),
    ("FIL-SEC-CH", "Filtro deshidratador para chiller", 980.0, 4),
    ("BOM-CH-3HP", "Bomba centrífuga 3 HP para chiller", 16500.0, 1),
    ("SEL-MEC-1", "Sello mecánico 1 in para bomba", 1350.0, 5),
    ("QUI-TE-20", "Químico anti-incrustante para torre, porrón 20 L", 2300.0, 6),
    ("BOM-TE-5HP", "Bomba de recirculación 5 HP torre de enfriamiento", 21400.0, 1),
    ("VEN-TE-ASP", "Aspa de ventilador para torre de enfriamiento", 6800.0, 1),
    ("SEN-PRES-10", "Transmisor de presión 0-10 bar 4-20 mA", 3100.0, 3),
    ("SEN-PRES-400", "Transductor de presión de fundido 0-400 bar", 12800.0, 2),
    ("SEN-NIV-1", "Sensor de nivel tipo flotador", 850.0, 4),
    ("SOL-24V", "Electroválvula solenoide 24 VDC 1/2 in", 1180.0, 6),
    ("ACO-L110", "Elemento de acople flexible L-110", 640.0, 6),
    ("TOR-M12", "Tornillería grado 8 M12 (kit)", 240.0, 30),
    ("CAB-SOL-10", "Cable de control blindado 10x18 AWG (metro)", 75.0, 200),
    ("LIM-DIEL-1", "Limpiador dieléctrico en aerosol", 145.0, 24),
    ("TRA-CON-24", "Fuente de 24 VDC 5 A para tablero", 1650.0, 3),
    ("PLC-DI-16", "Módulo de 16 entradas digitales para PLC", 6200.0, 1),
    ("TER-HM-SC", "Termorregulador: kit de reparación de bomba", 3450.0, 2),
    ("BOQ-HM-55", "Punta de boquilla para inyectora 55 mm", 2100.0, 3),
)


def alarms_for(modelo: str) -> list[Alarm]:
    return [alarm for alarm in ALARMS if alarm.modelo == modelo]


def model_by_code(modelo: str) -> Model:
    return next(model for model in MODELS if model.modelo == modelo)
