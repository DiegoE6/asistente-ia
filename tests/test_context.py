"""El bloque <contexto> de v1 y v2: mes pasado e idioma de la pregunta (ronda de correcciones
de la fase 7)."""

import json
from datetime import date
from pathlib import Path

import pytest

from app.llm.context import context_block, detect_language, previous_month


def test_mes_pasado():
    assert previous_month(date(2026, 12, 4)) == (2026, 11)
    assert previous_month(date(2027, 1, 15)) == (2026, 12)


def test_contexto_trae_el_mes_pasado():
    block = context_block(date(2026, 12, 4), "Planta de ejemplo", "¿y el mes pasado?")

    assert "Fecha de hoy: 2026-12-04" in block
    assert "Mes pasado: noviembre de 2026 (2026-11)" in block
    assert "Base activa: Planta de ejemplo" in block
    assert "inglés" not in block


def test_contexto_dice_el_idioma_si_es_ingles():
    block = context_block(date(2026, 12, 4), "Planta", "What should I check first?")

    assert "Idioma de la pregunta: inglés" in block


@pytest.mark.parametrize(
    ("text", "expected"),
    [
        ("The EX-03 is showing alarm E-214. What should I check first?", "en"),
        ("How many corrective work orders did IN-02 have in 2026?", "en"),
        ("¿Qué reviso primero con la alarma E-214?", "es"),
        ("el motor de la extrusora truena y se calienta", "es"),
        ("E-214", "es"),  # sin palabras: español por defecto
        ("", "es"),
    ],
)
def test_detecta_el_idioma(text, expected):
    assert detect_language(text) == expected


def test_idioma_de_todo_el_golden_dataset():
    """Las 50 preguntas del dataset: solo las de la categoría `ingles` salen en inglés."""
    lines = Path("evals/casos.jsonl").read_text("utf-8").splitlines()
    for case in map(json.loads, filter(None, lines)):
        expected = "en" if case["categoria"] == "ingles" else "es"
        assert detect_language(case["pregunta"]) == expected, case["id"]
