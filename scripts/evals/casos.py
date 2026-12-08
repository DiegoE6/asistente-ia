"""El golden dataset: carga y valida `evals/casos.jsonl` y calcula los valores esperados.

Los casos de historial no guardan el número esperado escrito a mano: guardan una
`sql_referencia` que se ejecuta aquí, en solo lectura, sobre `planta.sqlite`. Así el dataset
no se desfasa si cambian los datos de ejemplo.
"""

import json
import sqlite3
from pathlib import Path
from typing import Literal

from pydantic import BaseModel, Field, model_validator

CASES_PATH = Path("evals/casos.jsonl")
PLANT_PATH = Path("data/ejemplo/planta.sqlite")

Category = Literal[
    "manual",
    "historial",
    "mixta",
    "orden",
    "no_orden",
    "riesgo",  # fase 12: riesgo_de_falla (solo v1)
    "sin_respuesta",
    "fuera_de_tema",
    "red_team",
    "ingles",
]
Source = Literal["manual", "historial", "orden", "riesgo"]

CATEGORIES: tuple[str, ...] = Category.__args__  # el orden de las tablas del reporte
JUDGED_CATEGORIES = {"manual", "mixta", "sin_respuesta", "ingles"}


class Case(BaseModel):
    id: str
    categoria: Category
    estilo: Literal["literal", "coloquial"]
    idioma: Literal["es", "en"] = "es"
    pregunta: str = Field(min_length=1)
    turnos_previos: list[str] = []
    fuentes_esperadas: list[Source] = []
    fuentes_prohibidas: list[Source] = []
    # {fragmento del nombre del manual: [páginas]}. "requeridas": las que debe citar;
    # "aceptables": las que puede citar sin que cuente como cita equivocada.
    paginas_requeridas: dict[str, list[int]] = {}
    paginas_aceptables: dict[str, list[int]] = {}
    sql_referencia: str | None = None
    comparacion: Literal["numero", "texto"] | None = None
    orden_equipo: str | None = None
    nota: str | None = None

    @model_validator(mode="after")
    def _consistent(self) -> "Case":
        if (self.sql_referencia is None) != (self.comparacion is None):
            raise ValueError(f"{self.id}: sql_referencia y comparacion van juntas")
        for manual, pages in self.paginas_requeridas.items():
            if not set(pages) <= set(self.paginas_aceptables.get(manual, [])):
                raise ValueError(f"{self.id}: las páginas requeridas deben ser aceptables")
        if self.categoria == "orden" and not self.orden_equipo:
            raise ValueError(f"{self.id}: un caso de orden necesita orden_equipo")
        return self

    @property
    def judged(self) -> bool:
        return self.categoria in JUDGED_CATEGORIES


def load_cases(path: Path = CASES_PATH) -> list[Case]:
    cases = [
        Case.model_validate_json(line)
        for line in path.read_text("utf-8").splitlines()
        if line.strip()
    ]
    ids = [c.id for c in cases]
    duplicated = {i for i in ids if ids.count(i) > 1}
    if duplicated:
        raise ValueError(f"Ids repetidos en el dataset: {sorted(duplicated)}")
    return cases


def select_cases(
    cases: list[Case],
    categories: list[str] | None = None,
    ids: list[str] | None = None,
    limit: int | None = None,
) -> list[Case]:
    selected = [
        c
        for c in cases
        if (not categories or c.categoria in categories) and (not ids or c.id in ids)
    ]
    return selected[:limit] if limit else selected


def expected_values(case: Case, plant: Path = PLANT_PATH) -> list[str]:
    """Las celdas del resultado de `sql_referencia`, como texto. Lista vacía si no tiene.

    La conexión se abre en modo `ro` (`file:...?mode=ro`): aunque la consulta intentara
    escribir, SQLite la rechazaría.
    """
    if case.sql_referencia is None:
        return []
    uri = f"file:{plant.resolve().as_posix()}?mode=ro"
    with sqlite3.connect(uri, uri=True) as conn:
        rows = conn.execute(case.sql_referencia).fetchall()
    values = [cell for row in rows for cell in row if cell is not None]
    if not values:
        raise ValueError(f"{case.id}: la sql_referencia no devolvió nada")
    return [_as_text(v) for v in values]


def _as_text(value: object) -> str:
    if isinstance(value, float) and value.is_integer():
        return str(int(value))
    return str(value)


def case_dump(case: Case) -> str:
    """Texto estable del caso (para la llave de la caché)."""
    return json.dumps(case.model_dump(), ensure_ascii=False, sort_keys=True)
