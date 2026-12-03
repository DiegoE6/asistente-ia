"""Nodo `revision_salida`: guardrail en código (sin Claude) sobre la respuesta final.

Nivel 1 — ¿tiene fuente? Si la respuesta da datos concretos (números o códigos como E-214) y
no tiene una cita válida del manual, una consulta SQL ni una orden ya resuelta por una
persona, se marca.

Nivel 2 — ¿los números salen de algún lado? Cada número de la respuesta debe aparecer en los
resultados de las herramientas (filas SQL, fragmentos, esquema), en la pregunta o en la orden.
Si no, va en `numeros_no_verificados`. Se normalizan formatos ("2,000" = "2000", "0,8" = "0.8",
"03" = "3"). Se ignoran los enteros del 0 al 10 (pasos, "2 veces"...), los ids y las marcas de
cita [1], que darían falsas alarmas.

Nunca bloquea: solo agrega una advertencia visible y un evento `revision` (lo usan las evals
de la fase 6).
"""

import json
import re
from decimal import Decimal, InvalidOperation
from typing import Any

from langgraph.runtime import Runtime

from app.graph.deps import GraphDeps, emitter
from app.graph.nodes import remember
from app.graph.state import GraphState

UUID_RE = re.compile(r"\b[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}\b", re.I)
CITATION_RE = re.compile(r"\[\d+\]")
LIST_MARKER_RE = re.compile(r"^\s*\d+[.)]\s", re.M)
NUMBER_RE = re.compile(r"(?<![\w.,])\d+(?:[.,]\d+)*")
CODE_RE = re.compile(r"\b[A-Z]{1,3}-\d+\b")
TRIVIAL_MAX = 10


def _clean_answer(text: str) -> str:
    """Solo en la respuesta: ids, marcas de cita [1] y números de lista ("1. ") no son datos.
    (En la evidencia no: ahí "[[26]]" es una fila SQL, no una cita.)"""
    text = UUID_RE.sub(" ", text)
    text = CITATION_RE.sub(" ", text)
    return LIST_MARKER_RE.sub(" ", text)


def _canonical(value: str) -> str | None:
    try:
        number = Decimal(value)
    except InvalidOperation:
        return None
    if number == number.to_integral_value():
        return str(int(number))
    return format(number.normalize(), "f")


def number_forms(token: str) -> set[str]:
    """Todas las lecturas razonables de un número escrito: '2,000' -> {'2000', '2'}..."""
    token = token.rstrip(".,")
    candidates = set()
    if re.fullmatch(r"\d{1,3}(,\d{3})+(\.\d+)?", token):  # 2,000 / 1,234.5
        candidates.add(token.replace(",", ""))
    if re.fullmatch(r"\d{1,3}(\.\d{3})+(,\d+)?", token):  # 2.000 / 1.234,5 (estilo español)
        candidates.add(token.replace(".", "").replace(",", "."))
    if re.fullmatch(r"\d+,\d+", token):  # 0,8
        candidates.add(token.replace(",", "."))
    if re.fullmatch(r"\d+(\.\d+)?", token):
        candidates.add(token)
    return {c for c in (_canonical(x) for x in candidates) if c is not None}


def numbers_in(text: str) -> list[str]:
    return NUMBER_RE.findall(text)


def _is_trivial(token: str) -> bool:
    forms = number_forms(token)
    return bool(forms) and all(f.isdigit() and int(f) <= TRIVIAL_MAX for f in forms)


def review(
    answer: str,
    evidence: list[str],
    has_citations: bool,
    has_sql: bool,
    has_resolved_order: bool = False,
) -> dict[str, Any]:
    """La revisión pura (sin grafo), para probarla directo.

    Una orden que una persona ya aprobó o rechazó cuenta como fuente: la respuesta solo
    repite los datos que esa persona vio en la propuesta (falso aviso de la fase 5).
    """
    known: set[str] = set()
    for text in evidence:
        for token in numbers_in(text):
            known |= number_forms(token)

    checked: dict[str, bool] = {}
    for token in numbers_in(_clean_answer(answer)):
        token = token.rstrip(".,")
        if token in checked or _is_trivial(token):
            continue
        checked[token] = bool(number_forms(token) & known)

    concrete = bool(checked) or bool(CODE_RE.search(_clean_answer(answer)))
    has_source = has_citations or has_sql or has_resolved_order
    unverified = [token for token, ok in checked.items() if not ok]
    warnings = []
    if concrete and not has_source:
        warnings.append("La respuesta da datos concretos sin cita de manual ni consulta SQL.")
    if unverified:
        warnings.append(
            "Estos números no aparecen en los resultados de las herramientas ni en la pregunta: "
            + ", ".join(unverified)
            + ". Verifícalos antes de usarlos."
        )
    return {
        "con_fuente": has_source,
        "datos_concretos": concrete,
        "numeros_revisados": len(checked),
        "numeros_verificados": len(checked) - len(unverified),
        "numeros_no_verificados": unverified,
        "advertencias": warnings,
    }


def revision_salida(state: GraphState, runtime: Runtime[GraphDeps]) -> dict[str, Any]:
    deps = runtime.context
    findings = state.get("hallazgos", [])
    evidence = [state["mensaje"], state.get("consulta") or "", deps.today.isoformat()]
    for finding in findings:
        evidence += finding.get("evidencia", [])
    for key in ("propuesta", "orden"):
        if state.get(key):
            evidence.append(json.dumps(state[key], ensure_ascii=False))
    answer = state.get("respuesta", "")
    result = review(
        answer,
        evidence,
        has_citations=bool(state.get("citas")),
        has_sql=any(f.get("sqls") for f in findings),
        has_resolved_order=bool(state.get("orden")),
    )
    emit = emitter()
    emit("revision", result)
    if result["advertencias"]:
        note = "\n\n⚠️ Revisión automática: " + " ".join(result["advertencias"])
        emit("texto", {"texto": note})
        answer += note
    return {"revision": result, "respuesta": answer, "turnos": remember(state, answer)}
