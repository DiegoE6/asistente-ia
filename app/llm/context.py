"""El bloque <contexto> que la app agrega a cada pregunta (v1 y v2).

Trae datos que el modelo resolvía mal por su cuenta y que el código sabe con certeza:
- la fecha de hoy y el **mes pasado** ya calculado ("el mes pasado" es el mes calendario
  anterior a hoy, no el anterior a una fecha que se mencionó en la conversación);
- el **idioma de la pregunta** cuando es inglés: todo lo que la app manda (contexto,
  resultados, notas) está en español y el modelo tendía a contestar en español.
"""

import re
from datetime import date

MONTHS = (
    "enero",
    "febrero",
    "marzo",
    "abril",
    "mayo",
    "junio",
    "julio",
    "agosto",
    "septiembre",
    "octubre",
    "noviembre",
    "diciembre",
)

# Palabras muy comunes que casi solo aparecen en un idioma. "a", "no" o "me" no cuentan
# porque existen en los dos.
ENGLISH = {
    "the",
    "is",
    "are",
    "was",
    "were",
    "what",
    "which",
    "who",
    "how",
    "why",
    "when",
    "where",
    "does",
    "do",
    "did",
    "should",
    "could",
    "would",
    "can",
    "i",
    "my",
    "it",
    "this",
    "that",
    "these",
    "those",
    "there",
    "and",
    "of",
    "to",
    "with",
    "for",
    "on",
    "in",
    "at",
    "from",
    "has",
    "have",
    "had",
    "many",
    "much",
    "check",
    "times",
    "happened",
    "keeps",
    "say",
    "says",
}
SPANISH = {
    "el",
    "la",
    "los",
    "las",
    "que",
    "qué",
    "es",
    "son",
    "fue",
    "de",
    "del",
    "y",
    "con",
    "para",
    "por",
    "en",
    "una",
    "un",
    "al",
    "se",
    "le",
    "lo",
    "como",
    "cómo",
    "cuántas",
    "cuántos",
    "cuál",
    "cuándo",
    "dónde",
    "hay",
    "tiene",
    "tuvo",
    "reviso",
    "checo",
    "mi",
    "esta",
    "este",
}


def previous_month(today: date) -> tuple[int, int]:
    """(año, mes) del mes calendario anterior: diciembre de 2026 -> (2026, 11)."""
    return (today.year - 1, 12) if today.month == 1 else (today.year, today.month - 1)


def detect_language(text: str) -> str:
    """'en' o 'es' con un conteo de palabras comunes. Ante la duda, español (el idioma
    habitual de la planta): solo es 'en' si hay al menos 2 palabras inglesas y más que
    españolas, y ningún signo ¿ o ¡."""
    if "¿" in text or "¡" in text:
        return "es"
    words = re.findall(r"[a-záéíóúñü]+", text.lower())
    english = sum(word in ENGLISH for word in words)
    spanish = sum(word in SPANISH for word in words)
    return "en" if english >= 2 and english > spanish else "es"


def context_block(today: date, source_name: str, message: str) -> str:
    year, month = previous_month(today)
    lines = [
        f"Fecha de hoy: {today.isoformat()}",
        f"Mes pasado: {MONTHS[month - 1]} de {year} ({year}-{month:02d})",
        f"Base activa: {source_name}",
    ]
    if detect_language(message) == "en":
        lines.append(
            "Idioma de la pregunta: inglés. Write the whole answer in English "
            "(the notes and data you receive are in Spanish: translate them)."
        )
    return "<contexto>\n" + "\n".join(lines) + "\n</contexto>"
