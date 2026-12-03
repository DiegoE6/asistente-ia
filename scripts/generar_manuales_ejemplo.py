"""Genera 3 manuales ficticios en inglés (PDF) en `data/ejemplo/manuales/`.

Uso:
    uv run python -m scripts.generar_manuales_ejemplo

Marca inventada (Halverd); nada copiado de manuales reales. Las alarmas y números de parte
salen del mismo catálogo que la planta de ejemplo, así que coinciden con la base.
El manual de la extrusora trae una página que es solo imagen (Figure 7-1), sin texto
seleccionable, para probar la detección de páginas que requieren OCR.

Requiere reportlab (dependencia de desarrollo).
"""

import argparse
from pathlib import Path

import pymupdf
from reportlab.lib import colors
from reportlab.lib.pagesizes import LETTER
from reportlab.lib.styles import ParagraphStyle, getSampleStyleSheet
from reportlab.lib.units import inch
from reportlab.platypus import (
    Flowable,
    ListFlowable,
    ListItem,
    PageBreak,
    Paragraph,
    SimpleDocTemplate,
    Spacer,
    Table,
    TableStyle,
)

from scripts.catalogo_ejemplo import COMPRESSOR, EXTRUDER, INJECTION, Alarm, Model, alarms_for

DEFAULT_OUTPUT_DIR = Path("data/ejemplo/manuales")

FILENAMES = {
    "HX-90": "halverd-hx-90-extruder-manual.pdf",
    "HM-250": "halverd-hm-250-injection-molding-manual.pdf",
    "HC-55": "halverd-hc-55-compressor-manual.pdf",
}

STYLES = getSampleStyleSheet()
BODY = STYLES["BodyText"]
CELL = ParagraphStyle("cell", parent=BODY, fontSize=8.5, leading=10.5)
CELL_BOLD = ParagraphStyle("cell_bold", parent=CELL, fontName="Helvetica-Bold")
NOTE = ParagraphStyle("note", parent=BODY, textColor=colors.HexColor("#8a1c1c"))

PARTS_EN = {
    "ROD-6316-C3": "Deep groove ball bearing 6316-C3, main motor drive end",
    "ROD-6314-C3": "Deep groove ball bearing 6314-C3, main motor non-drive end",
    "GRA-EP2-400": "Lithium EP2 grease, 400 g cartridge",
    "RES-HX-45": "Ceramic heater band 4.5 kW, 90 mm barrel",
    "TER-CER-10": "Ceramic heater terminal (pack of 10)",
    "TC-J-150": "Type J thermocouple, 150 mm probe",
    "MAL-CP-90": "Screen pack for 90 mm screen changer",
    "VEN-VFD-120": "Drive cooling fan 120 mm",
    "ACE-VG220-20": "Gear oil ISO VG 220, 20 L",
    "RET-HX-80": "Gearbox input shaft seal 80x110x12",
    "FIL-HID-10": "Hydraulic return filter, 10 micron",
    "SEL-HM-KIT": "Hydraulic pump seal kit",
    "SEN-PROX-M18": "Inductive proximity sensor M18 PNP",
    "INT-SEG-PU": "Safety gate switch with actuator",
    "ACE-HID46-200": "Hydraulic oil ISO VG 46, 200 L drum",
    "BOQ-HM-55": "Nozzle tip for 55 mm screw",
    "FIL-ACE-HC55": "Oil filter",
    "FIL-AIRE-HC55": "Air intake filter element",
    "SEP-HC55": "Oil separator element",
    "CON-95A": "Main contactor 95 A",
    "VAL-DREN-12": "Electronic condensate drain valve",
    "ACE-VG46-20": "Synthetic compressor oil ISO VG 46, 20 L",
}

SPARE_PARTS = {
    "HX-90": ("ROD-6316-C3", "ROD-6314-C3", "GRA-EP2-400", "RES-HX-45", "TER-CER-10",
              "TC-J-150", "MAL-CP-90", "VEN-VFD-120", "ACE-VG220-20", "RET-HX-80"),
    "HM-250": ("FIL-HID-10", "SEL-HM-KIT", "SEN-PROX-M18", "INT-SEG-PU", "TC-J-150",
               "ACE-HID46-200", "BOQ-HM-55"),
    "HC-55": ("FIL-ACE-HC55", "FIL-AIRE-HC55", "SEP-HC55", "CON-95A", "VAL-DREN-12",
              "ACE-VG46-20"),
}  # fmt: skip

# Mantenimiento preventivo: (tarea, frecuencia, notas)
PREVENTIVE = {
    "HX-90": (
        ("Check barrel zone temperatures vs. set points", "Daily", "Deviation > 5 °C: see E-101"),
        ("Check melt pressure before and after screen changer", "Daily", "Difference > 80 bar"),
        ("Listen to main motor and gearbox for abnormal noise", "Daily", ""),
        ("Check gearbox oil level (sight glass)", "Weekly", "ISO VG 220"),
        ("Clean hopper magnet", "Weekly", ""),
        ("Inspect heater bands, terminals and thermocouples", "Monthly", "Machine isolated"),
        ("Measure vibration on main motor bearings", "Monthly", "Good < 4.5 mm/s RMS"),
        ("Grease main motor bearings (DE and NDE)", "Every 2,000 h", "EP2, 35 g each"),
        ("Check coupling alignment", "Quarterly", "Max. 0.05 mm offset"),
        ("Clean drive heatsink and check cooling fan", "Quarterly", ""),
        ("Change gearbox oil", "Annually", "38 L ISO VG 220"),
        ("Measure screw and barrel wear", "Annually", ""),
    ),
    "HM-250": (
        ("Check hydraulic oil temperature and level", "Daily", "35-50 °C"),
        ("Test safety gate interlock", "Daily", "Machine must stop"),
        ("Check toggle central lubrication", "Weekly", ""),
        ("Inspect hydraulic hoses for leaks", "Weekly", ""),
        ("Check return filter clogging indicator", "Monthly", ""),
        ("Inspect ejector proximity sensor", "Monthly", "Gap 4 mm"),
        ("Take hydraulic oil sample for analysis", "Quarterly", "ISO 4406 18/16/13 max."),
        ("Clean oil cooler (plate heat exchanger)", "Semi-annually", ""),
        ("Change return filter element", "Annually", "Or when indicator is red"),
        ("Check platen parallelism", "Annually", ""),
    ),
    "HC-55": (
        ("Check discharge temperature and pressure", "Daily", "80-95 °C normal"),
        ("Check condensate drain operation", "Daily", "Press test button"),
        ("Check air filter indicator", "Weekly", ""),
        ("Clean cooler fins", "Monthly", "More often in summer"),
        ("Replace oil filter", "Every 2,000 h", ""),
        ("Replace air filter element", "Every 2,000 h", "Do not blow clean"),
        ("Change compressor oil", "Every 4,000 h", "32 L ISO VG 46 synthetic"),
        ("Replace oil separator element", "Every 4,000 h", "Or at 0.8 bar differential"),
        ("Test safety valve and thermostatic valve", "Annually", ""),
    ),
}

OPERATION = {
    "HX-90": (
        "Heat all barrel zones to set point and soak for at least 20 minutes before starting "
        "the screw. Starting with a cold barrel overloads the main drive (alarm E-410).",
        "Start the screw at 5-10 rpm, confirm melt pressure is stable, then increase speed "
        "in steps of 10 rpm.",
        "To shut down, reduce screw speed, purge the barrel with stabilized resin and stop "
        "the heating zones only after the screw has stopped.",
    ),
    "HM-250": (
        "Start the hydraulic pump and let oil reach 35 °C before running automatic cycles.",
        "Verify the safety gate interlock in manual mode at the start of every shift.",
        "Purge the barrel before changing material or color.",
    ),
    "HC-55": (
        "Check the oil level before starting. Start the compressor from the controller, "
        "never from the main disconnect.",
        "The compressor loads after 10 seconds. Normal discharge temperature is 80-95 °C.",
        "The compressor room must stay below 46 °C. In summer, verify that hot air from the "
        "cooler is ducted outside and does not recirculate to the intake.",
    ),
}

LOTO_STEPS = (
    "Notify operators and supervisors of the equipment that will be shut down.",
    "Stop the machine using the normal stop sequence.",
    "Open the main disconnect and isolate all other energy sources: hydraulic, pneumatic "
    "and thermal.",
    "Apply your personal lock and danger tag to every isolation point.",
    "Release stored energy: bleed hydraulic accumulators and air lines; allow hot surfaces "
    "to cool or wear heat-resistant gloves.",
    "Verify zero energy: press the start button and measure voltage at the motor terminals.",
    "Perform the work.",
    "Remove tools, reinstall guards. Only the person who applied a lock may remove it.",
)


class FigurePage(Flowable):
    """Diagrama del motor principal. Después se convierte en imagen (página sin texto)."""

    def __init__(self) -> None:
        super().__init__()
        self.width, self.height = 6.5 * inch, 7.5 * inch
        self.page_number: int | None = None

    def draw(self) -> None:
        self.page_number = self.canv.getPageNumber()
        c = self.canv
        c.setFont("Helvetica-Bold", 14)
        c.drawString(0, self.height - 20, "Figure 7-1  Main drive motor - bearing locations")
        c.setLineWidth(1.5)
        # gearbox, coupling, motor
        c.rect(20, 300, 120, 160)
        c.drawString(45, 470, "GEARBOX")
        c.rect(140, 365, 40, 30)
        c.rect(180, 320, 230, 120)
        c.drawString(215, 450, "MAIN MOTOR 160 kW")
        c.setFont("Helvetica", 11)
        c.line(160, 365, 160, 297)
        c.drawCentredString(160, 285, "Coupling")
        c.line(140, 380, 440, 380)  # shaft
        # bearings
        for x, label, label_y in (
            (195, "DE bearing 6316-C3", 250),
            (395, "NDE bearing 6314-C3", 220),
        ):
            c.circle(x, 380, 14)
            c.line(x, 366, x, label_y + 12)
            c.setFont("Helvetica", 11)
            c.drawString(x - 40, label_y, label)
        # grease nipples
        c.setFont("Helvetica", 10)
        for x in (195, 395):
            c.line(x, 394, x, 480)  # del rodamiento a la grasera, pasando por el motor
            c.circle(x, 485, 5, fill=1)
        c.drawString(215, 500, "Grease nipples: EP2 lithium grease, 35 g every 2,000 h")
        c.setFont("Helvetica", 10)
        c.drawString(
            0, 150, "Vibration measuring points: horizontal and vertical on both bearings."
        )
        c.drawString(0, 132, "Alarm E-214: 7.1 mm/s RMS or 95 °C. Trip: 11.0 mm/s RMS.")


def _footer(model: Model):
    def draw(canvas, doc) -> None:
        canvas.saveState()
        canvas.setFont("Helvetica", 8)
        canvas.drawString(inch, 0.6 * inch, f"Halverd {model.name_en} - Operation and Maintenance")
        canvas.drawRightString(7.5 * inch, 0.6 * inch, f"Page {doc.page}")
        canvas.drawCentredString(
            4.25 * inch, 0.4 * inch, "Fictitious manual generated for a demo project."
        )
        canvas.restoreState()

    return draw


def _table(rows: list[list], widths: list[float]) -> Table:
    data = [
        [Paragraph(str(cell), CELL_BOLD if i == 0 else CELL) for cell in row]
        for i, row in enumerate(rows)
    ]
    table = Table(data, colWidths=widths, repeatRows=1)
    table.setStyle(
        TableStyle(
            [
                ("GRID", (0, 0), (-1, -1), 0.5, colors.grey),
                ("BACKGROUND", (0, 0), (-1, 0), colors.HexColor("#dde3ea")),
                ("VALIGN", (0, 0), (-1, -1), "TOP"),
            ]
        )
    )
    return table


def _numbered(items) -> ListFlowable:
    return ListFlowable(
        [ListItem(Paragraph(item, BODY)) for item in items], bulletType="1", leftIndent=18
    )


def _story(model: Model, alarms: list[Alarm], figure: FigurePage | None) -> list:
    h1, h2 = STYLES["Heading1"], STYLES["Heading2"]
    story: list = [
        Spacer(1, 2 * inch),
        Paragraph("HALVERD", STYLES["Title"]),
        Paragraph(model.name_en, STYLES["Title"]),
        Paragraph("Operation and Maintenance Manual", STYLES["Heading2"]),
        Spacer(1, 0.3 * inch),
        Paragraph(f"Model {model.modelo} - Document OM-{model.modelo} - Revision C", BODY),
        Spacer(1, 1.5 * inch),
        Paragraph(
            "This is a fictitious manual generated for the asistente-ia demo project. "
            "Halverd is not a real manufacturer. Do not use these values on real equipment.",
            NOTE,
        ),
        PageBreak(),
        Paragraph("1. General description and specifications", h1),
        Paragraph(
            f"The Halverd {model.name_en} is designed for continuous three-shift operation in "
            "plastics processing plants. Read the safety section before any maintenance work.",
            BODY,
        ),
        Spacer(1, 0.2 * inch),
        _table(
            [["Item", "Value"], *[list(spec) for spec in model.specs_en]], [2.4 * inch, 4 * inch]
        ),
        PageBreak(),
        Paragraph("2. Safety", h1),
        Paragraph(
            "WARNING: hazardous voltage, hot surfaces and stored hydraulic or pneumatic energy. "
            "Only trained personnel may open guards or electrical cabinets.",
            NOTE,
        ),
        Paragraph("2.1 Lockout/tagout (LOTO) procedure", h2),
        _numbered(LOTO_STEPS),
        Paragraph("2.2 Personal protective equipment", h2),
        Paragraph(
            "Safety glasses, safety shoes, hearing protection and heat-resistant gloves when "
            "working near heated parts.",
            BODY,
        ),
        PageBreak(),
        Paragraph("3. Operation", h1),
        *[Paragraph(text, BODY) for text in OPERATION[model.modelo]],
        PageBreak(),
        Paragraph("4. Preventive maintenance schedule", h1),
        Paragraph("Frequencies assume three-shift operation (approx. 500 h per month).", BODY),
        Spacer(1, 0.15 * inch),
        _table(
            [["Task", "Frequency", "Notes"], *[list(row) for row in PREVENTIVE[model.modelo]]],
            [3.3 * inch, 1.1 * inch, 2.1 * inch],
        ),
        PageBreak(),
        Paragraph("5. Alarm codes", h1),
        Paragraph(
            "Alarms are shown on the HMI with their code. Severity: high = stop the machine, "
            "medium = correct in the current shift, low = correct at the next stop.",
            BODY,
        ),
        Spacer(1, 0.15 * inch),
        _table(
            [
                ["Code", "Description", "Probable cause", "Action"],
                *[[a.codigo, a.title_en, a.cause_en, a.action_en] for a in alarms],
            ],
            [0.6 * inch, 1.6 * inch, 2.1 * inch, 2.2 * inch],
        ),
        PageBreak(),
        Paragraph("6. Troubleshooting", h1),
    ]
    for index, alarm in enumerate(alarms):
        if index and index % 2 == 0:
            story.append(PageBreak())
        story += [
            Paragraph(f"6.{index + 1} {alarm.codigo} - {alarm.title_en}", h2),
            Paragraph(f"<b>Probable cause:</b> {alarm.cause_en}", BODY),
            Paragraph("<b>Check in this order:</b>", BODY),
            _numbered(alarm.checks_en),
            Spacer(1, 0.2 * inch),
        ]
    story.append(PageBreak())
    if figure is not None:
        story += [figure, PageBreak()]
    story += [
        Paragraph("7. Recommended spare parts", h1),
        _table(
            [
                ["Part number", "Description"],
                *[[p, PARTS_EN[p]] for p in SPARE_PARTS[model.modelo]],
            ],
            [1.6 * inch, 4.8 * inch],
        ),
        PageBreak(),
        Paragraph("8. Warranty and service", h1),
        Paragraph(
            "Warranty: 12 months from commissioning, provided the preventive maintenance "
            "schedule in section 4 is followed and only original spare parts are used.",
            BODY,
        ),
        Paragraph(
            "Record every alarm, its cause and the corrective action in the plant maintenance "
            "system. Repeated alarms on the same machine usually point to a root cause that "
            "has not been corrected.",
            BODY,
        ),
    ]
    return story


def _rasterize_page(path: Path, page_number: int) -> None:
    """Reemplaza la página por una imagen de sí misma: se ve igual pero ya no tiene texto."""
    document = pymupdf.open(path)
    try:
        index = page_number - 1
        rect = document[index].rect
        pixmap = document[index].get_pixmap(dpi=110)
        document.delete_page(index)
        page = document.new_page(pno=index, width=rect.width, height=rect.height)
        page.insert_image(page.rect, pixmap=pixmap)
        tmp = path.with_suffix(".tmp.pdf")
        document.save(tmp, garbage=3, deflate=True)
    finally:
        document.close()
    tmp.replace(path)


def build_manual(model: Model, output: Path, with_figure: bool = False) -> int:
    """Genera el PDF de un modelo y devuelve su número de páginas."""
    output.parent.mkdir(parents=True, exist_ok=True)
    figure = FigurePage() if with_figure else None
    document = SimpleDocTemplate(
        str(output),
        pagesize=LETTER,
        title=f"Halverd {model.name_en} - Operation and Maintenance Manual",
        author="Halverd (fictitious)",
        subject=model.modelo,  # la app lo usa como equipo_modelo al cargar el manual
        invariant=True,  # sin fecha de creación aleatoria: mismo PDF cada vez
    )
    footer = _footer(model)
    document.build(
        _story(model, alarms_for(model.modelo), figure), onFirstPage=footer, onLaterPages=footer
    )
    if figure is not None and figure.page_number is not None:
        _rasterize_page(output, figure.page_number)
    with pymupdf.open(output) as pdf:
        return pdf.page_count


def generate(output_dir: Path) -> dict[str, int]:
    pages = {}
    for model in (EXTRUDER, INJECTION, COMPRESSOR):
        path = output_dir / FILENAMES[model.modelo]
        pages[path.name] = build_manual(model, path, with_figure=model is EXTRUDER)
    return pages


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--salida", type=Path, default=DEFAULT_OUTPUT_DIR)
    args = parser.parse_args()
    for name, count in generate(args.salida).items():
        print(f"{args.salida / name}: {count} páginas")


if __name__ == "__main__":
    main()
