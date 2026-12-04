"""Reporte de falla en texto libre -> datos validados (salida estructurada).

Se usan los *structured outputs* de la API (`output_config.format` con un JSON Schema): Claude
solo puede generar JSON que cumpla el esquema. No se usa "tool use forzado" porque
`tool_choice` forzado da error 400 en Sonnet 5.5, que es uno de los modelos permitidos.

El esquema sale del modelo Pydantic con `anthropic.transform_schema`. Se llama a
`messages.create` y se valida aquí (en vez de `messages.parse`) para conservar el texto que
devolvió Claude y poder mandarle el error en el reintento.
"""

import logging
import re
from typing import Literal

import anthropic
from fastapi import HTTPException, status
from pydantic import BaseModel, Field, ValidationError, field_validator

from app.config import Settings
from app.llm.cache import cached_system
from app.llm.client import resolve_model
from app.llm.costs import Uso, add_usage
from app.llm.errors import REFUSAL, translate
from app.llm.prompts import REPORT_PROMPT, load_prompt
from app.observability.llm import llm_call

logger = logging.getLogger(__name__)

# Letras y números separados por guiones, con al menos un número: EX-03, E-214, COMP-A1.
# Máximo 20 caracteres.
CODE_RE = re.compile(r"[A-Z0-9]+(?:-[A-Z0-9]+)*")
CODE_MAX = 20
MAX_ATTEMPTS = 2  # el intento original más un reintento con el error


class ReporteFalla(BaseModel):
    equipo_codigo: str | None = Field(
        description="Código del equipo, p. ej. EX-03; null si no se menciona"
    )
    codigo_alarma: str | None = Field(
        description="Código de alarma, p. ej. E-214; null si no se menciona"
    )
    sintomas: list[str] = Field(description="Síntomas observados, frases cortas en español")
    severidad: Literal["baja", "media", "alta", "critica"]
    categoria: Literal["mecanica", "electrica", "neumatica", "hidraulica", "control", "otra"]
    requiere_paro: bool | None = Field(description="null si el texto no permite saberlo")
    resumen: str = Field(description="Una oración en español, sin agregar hechos")

    @field_validator("equipo_codigo", "codigo_alarma")
    @classmethod
    def code_format(cls, value: str | None) -> str | None:
        """'ex 03' -> 'EX-03'. Si no parece un código, falla y se reintenta con el error."""
        if value is None:
            return None
        code = re.sub(r"[\s_]+", "-", value.strip().upper())
        has_digit = any(char.isdigit() for char in code)  # 'LA-EXTRUSORA-TRES' no es un código
        if not has_digit or len(code) > CODE_MAX or not CODE_RE.fullmatch(code):
            raise ValueError(
                f"'{value}' no es un código válido: usa letras y números separados por guion, "
                "como EX-03 o E-214, o null si el texto no lo menciona"
            )
        return code


# Se calcula una vez: el JSON Schema que se manda a la API.
REPORT_SCHEMA = anthropic.transform_schema(ReporteFalla)


class ReportRequest(BaseModel):
    texto: str = Field(
        min_length=1,
        examples=["la EX-03 empezó a vibrar fuerte y se botó con E-214 a las 3am, olía a quemado"],
    )
    modelo: str | None = None


class StructuredReport(BaseModel):
    reporte: ReporteFalla
    advertencias: list[str]
    prompt_version: str
    uso: Uso


def mentioned_in(code: str, text: str) -> bool:
    """¿Aparece `code` en `text`, sin importar mayúsculas, guiones ni espacios?

    'EX-03' aparece en "la ex03", "la EX 03" o "la Ex-03", pero no en "EX-031": entre los
    caracteres se permiten separadores y antes y después no puede haber otra letra o número.
    """
    chars = re.sub(r"[^a-z0-9]", "", code.lower())
    if not chars:
        return False
    separators = r"[\s\-_./]*"
    pattern = r"(?<![a-z0-9])" + separators.join(map(re.escape, chars)) + r"(?![a-z0-9])"
    return re.search(pattern, text, flags=re.IGNORECASE) is not None


def _drop_invented_codes(report: ReporteFalla, text: str) -> tuple[ReporteFalla, list[str]]:
    """Los códigos que no aparecen en el texto se ponen en null, con una advertencia."""
    warnings: list[str] = []
    updates: dict[str, None] = {}
    for field, label in (("equipo_codigo", "equipo"), ("codigo_alarma", "alarma")):
        code = getattr(report, field)
        if code is not None and not mentioned_in(code, text):
            updates[field] = None
            warnings.append(
                f"Se descartó el código de {label} '{code}' porque no aparece en el texto del "
                "reporte."
            )
    return report.model_copy(update=updates), warnings


def _validation_feedback(exc: ValidationError) -> str:
    details = "; ".join(
        f"{'.'.join(str(part) for part in error['loc']) or 'respuesta'}: {error['msg']}"
        for error in exc.errors()
    )
    return (
        f"Tu respuesta anterior no pasó la validación: {details}. "
        "Corrígela y responde de nuevo solo con el JSON."
    )


def structure_report(
    client: anthropic.Anthropic, settings: Settings, request: ReportRequest
) -> StructuredReport:
    model = resolve_model(settings, request.modelo)
    text = request.texto.strip()
    if not text or len(text) > settings.reporte_max_caracteres:
        raise HTTPException(
            status.HTTP_422_UNPROCESSABLE_CONTENT,
            f"El reporte debe tener entre 1 y {settings.reporte_max_caracteres} caracteres.",
        )
    prompt = load_prompt(REPORT_PROMPT)
    messages: list[dict] = [{"role": "user", "content": text}]
    usages: list[Uso] = []

    for attempt in range(1, MAX_ATTEMPTS + 1):
        try:
            with llm_call(
                settings, model, "reporte", prompt_version=prompt.version, iteration=attempt
            ) as call:
                response = client.messages.create(
                    model=model,
                    max_tokens=settings.reporte_max_tokens,
                    system=cached_system(settings, prompt.texto),
                    messages=messages,
                    output_config={
                        "effort": settings.anthropic_effort,
                        "format": {"type": "json_schema", "schema": REPORT_SCHEMA},
                    },
                )
                usages.append(call.finish(response.usage, response.stop_reason))
        except anthropic.AnthropicError as exc:
            raise translate(exc).to_http() from exc
        if response.stop_reason == "refusal":
            raise REFUSAL.to_http()

        raw = "".join(block.text for block in response.content if block.type == "text")
        try:
            report = ReporteFalla.model_validate_json(raw)
            break
        except ValidationError as exc:
            logger.warning("Reporte inválido en el intento %d: %s", attempt, exc.error_count())
            if attempt == MAX_ATTEMPTS:
                raise HTTPException(
                    status.HTTP_422_UNPROCESSABLE_CONTENT,
                    "La respuesta de Claude no pasó la validación ni después de un reintento.",
                ) from exc
            messages += [
                {"role": "assistant", "content": raw or "(respuesta vacía)"},
                {"role": "user", "content": _validation_feedback(exc)},
            ]

    report, warnings = _drop_invented_codes(report, text)
    return StructuredReport(
        reporte=report,
        advertencias=warnings,
        prompt_version=prompt.version,
        uso=add_usage(model, usages),
    )
