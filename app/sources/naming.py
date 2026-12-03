"""Normalización de nombres de tablas y columnas a snake_case sin acentos."""

import re
import unicodedata


def to_snake_case(name: str) -> str:
    """'Fecha de Apertura' -> 'fecha_de_apertura', 'HorasParo' -> 'horas_paro', 'Año' -> 'ano'.

    `unicodedata.normalize("NFKD", ...)` separa cada letra acentuada en la letra base más
    el acento como carácter aparte; después se descartan esos acentos (`combining`).
    """
    text = unicodedata.normalize("NFKD", name)
    text = "".join(char for char in text if not unicodedata.combining(char))
    text = re.sub(r"([a-z0-9])([A-Z])", r"\1_\2", text)  # camelCase -> camel_Case
    text = re.sub(r"[^0-9a-zA-Z]+", "_", text).strip("_").lower()
    if text and text[0].isdigit():
        text = f"c_{text}"  # un identificador SQL no debe empezar con número
    return text


def unique_names(names: list[str], fallback: str) -> list[str]:
    """Normaliza y evita nombres vacíos o repetidos: ['', 'a', 'A'] -> ['columna_1', 'a', 'a_2']."""
    result: list[str] = []
    seen: set[str] = set()
    for position, raw in enumerate(names, start=1):
        base = to_snake_case(raw) or f"{fallback}_{position}"
        name, suffix = base, 2
        while name in seen:
            name = f"{base}_{suffix}"
            suffix += 1
        seen.add(name)
        result.append(name)
    return result
