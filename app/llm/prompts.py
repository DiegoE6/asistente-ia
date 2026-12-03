"""System prompts versionados: viven en `app/prompts/*.md`, no dentro del código.

El nombre del archivo es la versión (`mantenimiento_v1`). Para cambiar un prompt se crea
`mantenimiento_v2.md` y se cambia la constante; así cada respuesta dice qué versión usó y
se pueden comparar versiones en las evals (fase 6).
"""

from dataclasses import dataclass
from functools import lru_cache
from pathlib import Path

PROMPTS_DIR = Path(__file__).resolve().parent.parent / "prompts"

CHAT_PROMPT = "mantenimiento_v1"
REPORT_PROMPT = "reporte_falla_v1"
OCR_PROMPT = "ocr_v1"
RAG_PROMPT = "rag_v1"
AGENT_PROMPT = "agente_v1"


@dataclass(frozen=True)
class Prompt:
    version: str
    texto: str


@lru_cache
def load_prompt(version: str) -> Prompt:
    return Prompt(version=version, texto=(PROMPTS_DIR / f"{version}.md").read_text("utf-8").strip())
