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
AGENT_PROMPT = "agente_v2"  # fase 12: + riesgo_de_falla
# Fase 5: un prompt por nodo del grafo. GRAPH_VERSION identifica las conversaciones de /v2.
GRAPH_VERSION = "multiagente_v1"
ROUTER_PROMPT = "router_v1"
MANUAL_AGENT_PROMPT = "agente_manual_v1"
HISTORY_AGENT_PROMPT = "agente_historial_v1"
ORDERS_AGENT_PROMPT = "agente_ordenes_v1"
SYNTHESIS_PROMPT = "sintesis_v1"


@dataclass(frozen=True)
class Prompt:
    version: str
    texto: str


@lru_cache
def load_prompt(version: str) -> Prompt:
    return Prompt(version=version, texto=(PROMPTS_DIR / f"{version}.md").read_text("utf-8").strip())
