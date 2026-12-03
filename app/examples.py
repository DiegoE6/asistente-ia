"""Registra la planta de ejemplo y los manuales de ejemplo al arrancar, si faltan.

Los archivos viven en `DATA_DIR/ejemplo/` (se suben al repo). Si ya están registrados en
Postgres no se hace nada, así que se puede llamar en cada arranque.
"""

import logging
from uuid import uuid4

from app.config import Settings
from app.manuals.extract import extract_pdf
from app.manuals.repository import ManualRepository
from app.sources.readonly import count_tables
from app.sources.repository import SourceRepository

logger = logging.getLogger(__name__)

EXAMPLE_PLANT = "ejemplo/planta.sqlite"
EXAMPLE_PLANT_NAME = "Planta de ejemplo (plásticos, Monterrey)"
EXAMPLE_MANUALS_DIR = "ejemplo/manuales"


def load_examples(
    settings: Settings, sources: SourceRepository, manuals: ManualRepository
) -> list[str]:
    """Registra lo que falte y devuelve las rutas relativas que registró."""
    registered: list[str] = []

    plant = settings.data_dir / EXAMPLE_PLANT
    if plant.exists() and sources.get_by_path(EXAMPLE_PLANT) is None:
        sources.create(
            source_id=uuid4(),
            nombre=EXAMPLE_PLANT_NAME,
            tipo="ejemplo",
            formato_original="sqlite",
            ruta_archivo=EXAMPLE_PLANT,
            tamano_bytes=plant.stat().st_size,
            num_tablas=count_tables(plant),
        )
        registered.append(EXAMPLE_PLANT)

    for pdf in sorted((settings.data_dir / EXAMPLE_MANUALS_DIR).glob("*.pdf")):
        relative = f"{EXAMPLE_MANUALS_DIR}/{pdf.name}"
        if manuals.get_by_path(relative) is not None:
            continue
        extracted = extract_pdf(pdf.read_bytes())
        manuals.create(
            manual_id=uuid4(),
            nombre_archivo=pdf.name,
            equipo_modelo=extracted.subject,
            idioma="en",
            ruta_archivo=relative,
            pages=extracted.pages,
        )
        registered.append(relative)

    for relative in registered:
        logger.info("Dato de ejemplo registrado: %s", relative)
    return registered
