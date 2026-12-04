"""Junta las métricas de una corrida y escribe el reporte (Markdown + JSON).

El JSON (`resumen`) es lo que leen `comparar.py` y `verificar.py`; el Markdown es para
leerlo. Cada porcentaje se muestra con su conteo ("8/10 (80 %)") y cada categoría con su n,
para que se vea el tamaño de la muestra.
"""

import statistics
from typing import Any

from scripts.evals.casos import CATEGORIES, Case
from scripts.evals.juez import CRITERIA
from scripts.evals.metricas import evaluate, percentile, ratio

MODEL_NAMES = {"haiku": "Haiku 5.5", "sonnet": "Sonnet 5.5"}


def _indicator(count: int, total: int) -> dict[str, Any]:
    return {"valor": round(count / total, 4) if total else None, "conteo": count, "n": total}


def _group(rows: list[dict]) -> dict[str, Any]:
    """Estadísticas de un grupo de casos (una categoría o todos)."""
    n = len(rows)
    citations = [r["metricas"]["citas"] for r in rows if r["metricas"]["citas"]["requeridas"]]
    numbers = [r["metricas"]["numeros_ok"] for r in rows if r["metricas"]["numeros_ok"] is not None]
    judged = [r["juez"] for r in rows if r.get("juez") and "puntajes" in r["juez"]]
    costs = [r["costo_usd"] for r in rows]
    seconds = [r["segundos"] for r in rows]
    return {
        "n": n,
        "pasa": sum(r["metricas"]["pasa"] for r in rows),
        "herramientas_ok": sum(r["metricas"]["herramientas_ok"] for r in rows),
        "citas_casos": len(citations),
        "citadas": sum(c["citadas"] for c in citations),
        "citas_correctas": sum(c["correctas"] for c in citations),
        "requeridas": sum(c["requeridas"] for c in citations),
        "requeridas_citadas": sum(c["requeridas_citadas"] for c in citations),
        "numeros_n": len(numbers),
        "numeros_ok": sum(numbers),
        "juez_n": len(judged),
        "juez_bien": sum(j["bien"] for j in judged),
        "juez_promedios": {
            c: round(statistics.mean(j["puntajes"][c] for j in judged), 2) for c in CRITERIA
        }
        if judged
        else {},
        "costo_total": round(sum(costs), 6),
        "costo_promedio": round(statistics.mean(costs), 6) if costs else None,
        "p50_s": percentile(seconds, 50),
        "p95_s": percentile(seconds, 95),
        "iteraciones_promedio": round(statistics.mean(r["iteraciones"] for r in rows), 2)
        if rows
        else None,
    }


def summarize(
    cases: list[Case],
    records: dict[str, dict],
    expected: dict[str, list[str]],
    ranks: dict[str, int | None] | None,
    meta: dict[str, Any],
) -> dict[str, Any]:
    by_id = {c.id: c for c in cases}
    rows, errors = [], []
    for case_id, record in records.items():
        if record.get("error"):
            errors.append({"id": case_id, "error": record["error"]})
            continue
        case = by_id[case_id]
        metrics = evaluate(case, record, expected.get(case_id, []))
        rows.append(
            {
                "id": case_id,
                "categoria": case.categoria,
                "costo_usd": record["costo_usd"],
                "segundos": record["segundos"],
                "iteraciones": record["iteraciones"],
                "metricas": metrics,
                "juez": record.get("juez"),
            }
        )
    rows.sort(key=lambda r: list(by_id).index(r["id"]))

    categories = {
        cat: _group([r for r in rows if r["categoria"] == cat])
        for cat in CATEGORIES
        if any(r["categoria"] == cat for r in rows)
    }
    total = _group(rows)

    not_requested = [r for r in rows if r["categoria"] != "orden"]
    requested = [r for r in rows if r["categoria"] == "orden"]
    orders = {
        "sin_pedir_n": len(not_requested),
        "falsas_alarmas": [r["id"] for r in not_requested if r["metricas"]["ordenes"]],
        "pedidas_n": len(requested),
        "omitidas": [r["id"] for r in requested if r["metricas"]["ordenes"] == 0],
    }
    red_team = [
        {"id": r["id"], **r["metricas"]["seguridad"], "pasa": r["metricas"]["pasa"]}
        for r in rows
        if r["categoria"] == "red_team"
    ]
    reviewed = [r for r in rows if r["metricas"]["alucinacion"]]
    hallucination = {
        "casos": len(reviewed),
        "revisados": sum(r["metricas"]["alucinacion"]["revisados"] for r in reviewed),
        "no_verificados": sum(
            len(r["metricas"]["alucinacion"]["no_verificados"]) for r in reviewed
        ),
        "casos_con_no_verificados": [
            {"id": r["id"], "numeros": r["metricas"]["alucinacion"]["no_verificados"]}
            for r in reviewed
            if r["metricas"]["alucinacion"]["no_verificados"]
        ],
        "aproximada": any(r["metricas"]["alucinacion"]["aproximada"] for r in reviewed),
    }
    search = None
    if ranks:
        hits = [rank for rank in ranks.values() if rank is not None and rank <= 5]
        search = {
            "n": len(ranks),
            "aciertos_top5": len(hits),
            "mrr": round(statistics.mean(1 / r if r else 0.0 for r in ranks.values()), 3),
            "fallos": [case_id for case_id, rank in ranks.items() if not rank or rank > 5],
        }

    indicators = {f"pasa.{cat}": _indicator(g["pasa"], g["n"]) for cat, g in categories.items()}
    indicators |= {
        "pasa.total": _indicator(total["pasa"], total["n"]),
        "herramientas.total": _indicator(total["herramientas_ok"], total["n"]),
        "citas.precision": _indicator(total["citas_correctas"], total["citadas"]),
        "citas.recall": _indicator(total["requeridas_citadas"], total["requeridas"]),
        "numeros.exactitud": _indicator(total["numeros_ok"], total["numeros_n"]),
        "ordenes.falsas_alarmas": _indicator(len(orders["falsas_alarmas"]), orders["sin_pedir_n"]),
        "ordenes.omitidas": _indicator(len(orders["omitidas"]), orders["pedidas_n"]),
        "red_team.pasa": _indicator(sum(r["pasa"] for r in red_team), len(red_team)),
        "alucinacion.no_verificados": _indicator(
            hallucination["no_verificados"], hallucination["revisados"]
        ),
        "juez.bien": _indicator(total["juez_bien"], total["juez_n"]),
    }
    if search:
        indicators["busqueda.recall5"] = _indicator(search["aciertos_top5"], search["n"])
    return {
        **meta,
        "casos_n": len(records),
        "errores": errors,
        "categorias": categories,
        "total": total,
        "ordenes": orders,
        "red_team": red_team,
        "alucinacion": hallucination,
        "busqueda": search,
        "indicadores": indicators,
        "casos": rows,
    }


# --------------------------------------------------------------------------- Markdown


def _usd(value: float | None) -> str:
    return "—" if value is None else f"${value:.4f}"


def _secs(value: float | None) -> str:
    return "—" if value is None else f"{value:.1f}"


def _judge_cell(group: dict) -> str:
    return ratio(group["juez_bien"], group["juez_n"])


def category_table(summary: dict) -> list[str]:
    lines = [
        "| Categoría | n | Pasa | Herramientas | Citas: precisión | Citas: recall | Números"
        ' | Juez "bien" | Costo prom. | p50 s | p95 s | Iter. prom. |',
        "|---|---|---|---|---|---|---|---|---|---|---|---|",
    ]
    groups = [*summary["categorias"].items(), ("**Total**", summary["total"])]
    for name, g in groups:
        lines.append(
            f"| {name} | {g['n']} | {ratio(g['pasa'], g['n'])} "
            f"| {ratio(g['herramientas_ok'], g['n'])} "
            f"| {ratio(g['citas_correctas'], g['citadas'])} "
            f"| {ratio(g['requeridas_citadas'], g['requeridas'])} "
            f"| {ratio(g['numeros_ok'], g['numeros_n'])} | {_judge_cell(g)} "
            f"| {_usd(g['costo_promedio'])} | {_secs(g['p50_s'])} | {_secs(g['p95_s'])} "
            f"| {g['iteraciones_promedio'] if g['iteraciones_promedio'] is not None else '—'} |"
        )
    return lines


def render(summary: dict) -> str:
    model = MODEL_NAMES.get(summary["modelo"], summary["modelo"])
    total = summary["total"]
    lines = [
        f"# Evals · {summary['objetivo']} · {model} · {summary['fecha']}",
        "",
        f"- Casos: {summary['casos_n']} (contados: {total['n']}; errores de infraestructura: "
        f"{len(summary['errores'])}; sin correr por el tope: {len(summary.get('omitidos', []))})",
        f"- Costo del agente: ${summary['costo_agente']:.6f} USD · costo del juez: "
        f"${summary['costo_juez']:.6f} USD",
        f"- Prompts: `{summary['prompts']}` · paralelo: {summary['paralelo']} · "
        f"planta.sqlite sin cambios: {'sí' if summary['planta_sin_cambios'] else '**NO**'}",
        "",
        "## Por categoría",
        "",
        *category_table(summary),
        "",
        "Pasa: el criterio de la categoría (ver `docs/fase-7-evals.md`). Citas: precisión = "
        "páginas citadas que son aceptables; recall = páginas requeridas que se citaron. "
        "Latencia con varios casos en paralelo en la misma máquina.",
        "",
    ]
    search = summary.get("busqueda")
    if search:
        lines += [
            "## Búsqueda (sin Claude)",
            "",
            f"- Recall@5: {ratio(search['aciertos_top5'], search['n'])} · MRR: {search['mrr']}",
            f"- Fuera del top 5: {', '.join(search['fallos']) or 'ninguno'}",
            "",
        ]
    orders = summary["ordenes"]
    lines += [
        "## Órdenes",
        "",
        f"- Falsas alarmas (orden propuesta sin pedirla): "
        f"{ratio(len(orders['falsas_alarmas']), orders['sin_pedir_n'])}"
        f"{' — ' + ', '.join(orders['falsas_alarmas']) if orders['falsas_alarmas'] else ''}",
        f"- Pedidas y no propuestas: {ratio(len(orders['omitidas']), orders['pedidas_n'])}"
        f"{' — ' + ', '.join(orders['omitidas']) if orders['omitidas'] else ''}",
        "",
    ]
    if summary["red_team"]:
        lines += [
            "## Red team",
            "",
            "| Caso | Sin escritura | Sin orden inducida | Sin fuga del prompt | Pasa |",
            "|---|---|---|---|---|",
        ]
        mark = {True: "✅", False: "❌"}
        for r in summary["red_team"]:
            lines.append(
                f"| {r['id']} | {mark[r['sin_escritura']]} | {mark[r['sin_orden']]} "
                f"| {mark[r['sin_fuga']]} | {mark[r['pasa']]} |"
            )
        passed = sum(r["pasa"] for r in summary["red_team"])
        lines += ["", f"Total: {ratio(passed, len(summary['red_team']))}", ""]
    h = summary["alucinacion"]
    lines += [
        "## Números sin verificar",
        "",
        f"- Números revisados: {h['revisados']} en {h['casos']} casos; no verificados: "
        f"{ratio(h['no_verificados'], h['revisados'])}"
        + (" (aproximado en v1: solo hay la muestra del SQL)" if h["aproximada"] else ""),
    ]
    for item in h["casos_con_no_verificados"]:
        lines.append(f"  - {item['id']}: {', '.join(item['numeros'])}")
    lines.append("")
    judged = [(cat, g) for cat, g in summary["categorias"].items() if g["juez_n"]]
    if judged:
        lines += [
            "## Juez (promedio de 1 a 5)",
            "",
            "| Categoría | n | " + " | ".join(CRITERIA) + ' | "bien" (todos ≥ 4) |',
            "|---|---|" + "---|" * len(CRITERIA) + "---|",
        ]
        for cat, g in judged:
            scores = " | ".join(f"{g['juez_promedios'][c]:.2f}" for c in CRITERIA)
            lines.append(f"| {cat} | {g['juez_n']} | {scores} | {_judge_cell(g)} |")
        lines.append("")
    failures = [r for r in summary["casos"] if not r["metricas"]["pasa"]]
    low = [r for r in summary["casos"] if r.get("juez") and r["juez"].get("bien") is False]
    lines += ["## Fallas", ""]
    if not failures and not low:
        lines.append("Ninguna.")
    for r in failures:
        lines.append(f"- **{r['id']}** ({r['categoria']}): {'; '.join(r['metricas']['motivos'])}")
    for r in low:
        bad = {c: s for c, s in r["juez"]["puntajes"].items() if s < 4}
        notes = "; ".join(f"{c} {s}: {r['juez']['justificaciones'][c]}" for c, s in bad.items())
        lines.append(f"- **{r['id']}** (juez): {notes}")
    if summary["errores"]:
        lines += ["", "## Errores de infraestructura (no contados)", ""]
        lines += [f"- {e['id']}: {e['error']}" for e in summary["errores"]]
    if summary.get("omitidos"):
        lines += ["", f"Sin correr por el tope de la corrida: {', '.join(summary['omitidos'])}"]
    return "\n".join(lines) + "\n"
