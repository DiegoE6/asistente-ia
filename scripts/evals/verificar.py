"""Compara un reporte contra `evals/umbrales.json` y sale con error si algo bajó.

    uv run python -m scripts.evals.verificar                      # el reporte más reciente
    uv run python -m scripts.evals.verificar evals/reportes/X.json

Uso: antes de cambiar un prompt o de modelo, se corre la eval de las categorías afectadas y
luego este script. Si sale con código 1, el cambio empeoró algo que ya funcionaba.

Cada regla mira un indicador del reporte (`indicadores` en el JSON) con `min` o `max`. Si el
reporte no tiene ese indicador (por ejemplo, una corrida solo de historial no tiene red team),
la regla se salta y se avisa. Un indicador con menos casos que `n_min` también se salta.
"""

import argparse
import json
import sys
from pathlib import Path

from scripts.evals.metricas import ratio

THRESHOLDS = Path("evals/umbrales.json")
REPORTS_DIR = Path("evals/reportes")


def latest_report(directory: Path = REPORTS_DIR) -> Path | None:
    reports = sorted(p for p in directory.glob("*.json") if not p.name.startswith("resumen"))
    return reports[-1] if reports else None


def check(summary: dict, thresholds: dict) -> tuple[list[str], list[str], list[str]]:
    """(aprobadas, falladas, saltadas), cada una como líneas de texto."""
    passed, failed, skipped = [], [], []
    for rule in thresholds["reglas"]:
        name = rule["indicador"]
        indicator = summary["indicadores"].get(name)
        if not indicator or indicator["valor"] is None:
            skipped.append(f"{name}: no está en este reporte")
            continue
        if indicator["n"] < rule.get("n_min", 1):
            skipped.append(f"{name}: solo {indicator['n']} casos (mínimo {rule['n_min']})")
            continue
        value = indicator["valor"]
        shown = ratio(indicator["conteo"], indicator["n"])
        if "min" in rule and value < rule["min"]:
            failed.append(f"{name}: {shown}, mínimo {rule['min']:.0%}")
        elif "max" in rule and value > rule["max"]:
            failed.append(f"{name}: {shown}, máximo {rule['max']:.0%}")
        else:
            passed.append(f"{name}: {shown}")
    return passed, failed, skipped


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Verifica un reporte contra los umbrales")
    parser.add_argument("reporte", nargs="?", type=Path)
    parser.add_argument("--umbrales", type=Path, default=THRESHOLDS)
    args = parser.parse_args(argv)
    sys.stdout.reconfigure(encoding="utf-8")
    report = args.reporte or latest_report()
    if report is None:
        print("No hay reportes en evals/reportes.")
        return 1
    summary = json.loads(report.read_text("utf-8"))
    thresholds = json.loads(args.umbrales.read_text("utf-8"))
    passed, failed, skipped = check(summary, thresholds)
    print(f"Reporte: {report}")
    for line in passed:
        print(f"  ok     {line}")
    for line in skipped:
        print(f"  salta  {line}")
    for line in failed:
        print(f"  FALLA  {line}")
    if failed:
        print(f"{len(failed)} umbral(es) no se cumplen.")
        return 1
    print("Todos los umbrales se cumplen.")
    return 0


if __name__ == "__main__":
    sys.exit(main())
