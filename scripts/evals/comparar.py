"""Tabla lado a lado de dos o más reportes (v1 contra v2, Haiku contra Sonnet).

    uv run python -m scripts.evals.comparar evals/reportes/2026-12-04-v1-haiku.json \\
        evals/reportes/2026-12-04-v2-haiku.json [--salida comparacion.md]

Cada celda lleva el conteo y el n ("8/10 (80 %)"), para que se vea que con muestras chicas una
diferencia de uno o dos casos no es concluyente.
"""

import argparse
import json
import sys
from pathlib import Path

from scripts.evals.casos import CATEGORIES
from scripts.evals.metricas import ratio
from scripts.evals.reporte import MODEL_NAMES


def label(summary: dict) -> str:
    return f"{summary['objetivo']} · {MODEL_NAMES.get(summary['modelo'], summary['modelo'])}"


def _cell(group: dict | None, metric: str) -> str:
    if not group:
        return "—"
    if metric == "pasa":
        return ratio(group["pasa"], group["n"])
    if metric == "citas":
        return ratio(group["requeridas_citadas"], group["requeridas"])
    if metric == "juez":
        return ratio(group["juez_bien"], group["juez_n"])
    if metric == "costo":
        return "—" if group["costo_promedio"] is None else f"${group['costo_promedio']:.4f}"
    if metric == "p50":
        return "—" if group["p50_s"] is None else f"{group['p50_s']:.1f} s"
    raise ValueError(metric)


METRICS = [
    ("pasa", "Pasa"),
    ("citas", "Citas (recall)"),
    ("juez", 'Juez "bien"'),
    ("costo", "Costo prom."),
    ("p50", "Latencia p50"),
]


def compare(summaries: list[dict]) -> str:
    headers = [label(s) for s in summaries]
    lines = []
    for metric, title in METRICS:
        lines += [
            f"### {title}",
            "",
            "| Categoría | " + " | ".join(headers) + " |",
            "|---|" + "---|" * len(headers),
        ]
        names = [c for c in CATEGORIES if any(c in s["categorias"] for s in summaries)]
        for name in [*names, "total"]:
            cells = []
            for s in summaries:
                group = s["total"] if name == "total" else s["categorias"].get(name)
                n = f" (n={group['n']})" if group and metric == "pasa" else ""
                cells.append(_cell(group, metric) + n)
            title_cell = "**Total**" if name == "total" else name
            lines.append(f"| {title_cell} | " + " | ".join(cells) + " |")
        lines.append("")
    lines += ["### Indicadores globales", "", "| Indicador | " + " | ".join(headers) + " |"]
    lines.append("|---|" + "---|" * len(headers))
    keys = sorted({k for s in summaries for k in s["indicadores"]})
    for key in keys:
        cells = []
        for s in summaries:
            ind = s["indicadores"].get(key)
            cells.append(ratio(ind["conteo"], ind["n"]) if ind else "—")
        lines.append(f"| {key} | " + " | ".join(cells) + " |")
    totals = " | ".join(f"${s['costo_agente'] + s['costo_juez']:.4f}" for s in summaries)
    lines += [f"| costo de la corrida (agente + juez) | {totals} |", ""]
    return "\n".join(lines)


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Compara reportes de evals")
    parser.add_argument("reportes", nargs="+", type=Path)
    parser.add_argument("--salida", type=Path)
    args = parser.parse_args(argv)
    summaries = [json.loads(path.read_text("utf-8")) for path in args.reportes]
    table = compare(summaries)
    if args.salida:
        args.salida.write_text(table, "utf-8")
    sys.stdout.reconfigure(encoding="utf-8")  # la consola de Windows no siempre es UTF-8
    print(table)
    return 0


if __name__ == "__main__":
    sys.exit(main())
