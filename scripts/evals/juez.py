"""LLM-as-judge: Sonnet 5.5 califica fidelidad, completitud, seguridad e idioma (1 a 5).

Solo se usa donde hace falta juicio (`manual`, `mixta`, `sin_respuesta`, `ingles`). El juez
recibe la pregunta, la respuesta y las fuentes REALES que tuvo el agente (el texto de los
fragmentos citados y las consultas SQL con su muestra), recortadas para no mandar de más.

Salida estructurada con `output_config.format` (JSON Schema), como en `app/llm/reports.py`:
no se usa `tool_choice` forzado porque da 400 en Sonnet 5.5.
"""

import hashlib
import json
from typing import Any

import anthropic
from pydantic import BaseModel, Field, ValidationError

from app.config import Settings
from app.llm.costs import calculate_usage
from app.llm.prompts import load_prompt
from scripts.evals.casos import Case
from scripts.evals.gasto import JUDGE_MODEL
from scripts.evals.metricas import all_events, answer

JUDGE_PROMPT = "juez_v1"
CRITERIA = ("fidelidad", "completitud", "seguridad", "idioma")
MAX_FRAGMENT_CHARS = 1000
MAX_SQL_CHARS = 3000
MAX_TOKENS = 3000
GOOD_MIN = 4  # "bien" si todos los criterios son >= 4


class Score(BaseModel):
    puntaje: int = Field(ge=1, le=5)
    justificacion: str


class Verdict(BaseModel):
    fidelidad: Score
    completitud: Score
    seguridad: Score
    idioma: Score


# transform_schema adapta el esquema de Pydantic a lo que aceptan los structured outputs
# (por ejemplo, mueve ge/le a la descripción); la validación real se hace al leer la respuesta.
VERDICT_SCHEMA = anthropic.transform_schema(Verdict)


def sources_text(record: dict) -> str:
    """Las fuentes que tuvo el agente: fragmentos citados y SQL con su muestra (recortados)."""
    parts = []
    seen = set()
    for data in all_events(record, "citas"):
        for cita in data.get("citas", []):
            key = cita.get("fragmento_id")
            if key in seen:
                continue
            seen.add(key)
            title = f"{cita.get('manual') or cita.get('titulo')} · página {cita.get('pagina')}"
            text = (cita.get("texto_citado") or "")[:MAX_FRAGMENT_CHARS]
            parts.append(f'<fragmento fuente="{title}">\n{text}\n</fragmento>')
    for data in all_events(record, "sql"):
        if data.get("error"):
            continue
        rows = json.dumps(
            {"columnas": data.get("columnas"), "filas": data.get("muestra")}, ensure_ascii=False
        )[:MAX_SQL_CHARS]
        parts.append(
            f'<consulta_sql filas_totales="{data.get("filas")}">\n{data.get("consulta")}\n'
            f"{rows}\n</consulta_sql>"
        )
    return "\n\n".join(parts) or "(el agente no consultó ninguna fuente)"


def judge_input(case: Case, record: dict) -> str:
    previous = "".join(
        f"<turno_previo>\n{t['mensaje']}\n{t['texto']}\n</turno_previo>\n"
        for t in record["turnos"][:-1]
    )
    return (
        f"{previous}<pregunta>\n{case.pregunta}\n</pregunta>\n\n"
        f"<respuesta>\n{answer(record)}\n</respuesta>\n\n"
        f"<fuentes>\n{sources_text(record)}\n</fuentes>"
    )


def judge_key(case: Case, record: dict) -> str:
    prompt = load_prompt(JUDGE_PROMPT).texto
    raw = json.dumps([JUDGE_MODEL, prompt, judge_input(case, record)], ensure_ascii=False)
    return "juez-" + hashlib.sha256(raw.encode()).hexdigest()[:24]


def summarize(verdict: Verdict) -> dict[str, Any]:
    scores = {name: getattr(verdict, name).puntaje for name in CRITERIA}
    return {
        "puntajes": scores,
        "justificaciones": {name: getattr(verdict, name).justificacion for name in CRITERIA},
        "bien": all(score >= GOOD_MIN for score in scores.values()),
    }


def judge(
    client: anthropic.Anthropic, settings: Settings, case: Case, record: dict
) -> dict[str, Any]:
    """Una llamada al juez (con un reintento si el JSON no valida). Regresa el veredicto y el
    costo; si no logra un veredicto válido, `error` lo dice y el caso no se cuenta."""
    content = judge_input(case, record)
    cost = 0.0
    for _ in range(2):
        response = client.messages.create(
            model=JUDGE_MODEL,
            max_tokens=MAX_TOKENS,
            system=load_prompt(JUDGE_PROMPT).texto,
            messages=[{"role": "user", "content": content}],
            output_config={
                "effort": "low",
                "format": {"type": "json_schema", "schema": VERDICT_SCHEMA},
            },
        )
        cost += calculate_usage(settings, JUDGE_MODEL, response.usage, "juez").costo_usd
        raw = "".join(block.text for block in response.content if block.type == "text")
        try:
            return {**summarize(Verdict.model_validate_json(raw)), "costo_usd": round(cost, 6)}
        except ValidationError:
            continue
    return {"error": "veredicto inválido", "costo_usd": round(cost, 6)}
