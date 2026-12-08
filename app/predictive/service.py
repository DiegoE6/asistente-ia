"""Punto de entrada único al riesgo de falla para la herramienta, la API y el MCP (fase 12).

El modelo solo está validado con la planta de ejemplo: cualquier otra base (aunque tenga una
tabla `lecturas_sensores`) recibe un mensaje claro en vez de una predicción. Adaptarlo a
otras plantas es trabajo futuro (ver docs/modelo-riesgo.md).
"""

from pathlib import Path

from app.examples import EXAMPLE_PLANT
from app.predictive.predict import ONLY_EXAMPLE, RiskReport, RiskUnavailable, assess
from app.sources.repository import Source


def is_example(source: Source) -> bool:
    return source.tipo == "ejemplo" and source.ruta_archivo == EXAMPLE_PLANT


def assess_source(source: Source, data_dir: Path, timeout_s: float) -> RiskReport:
    """El reporte de riesgo de `source`. Lanza RiskUnavailable con un mensaje para el usuario."""
    if not is_example(source):
        raise RiskUnavailable(ONLY_EXAMPLE)
    path = data_dir / source.ruta_archivo
    if not path.exists():
        raise RiskUnavailable("El archivo de la planta de ejemplo no existe.")
    return assess(path, timeout_s=timeout_s)
