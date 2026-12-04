"""Calibración del juez: tú calificas ~10 respuestas a mano y se mide el acuerdo con el juez.

    uv run python -m scripts.evals.calibrar --generar RESULTADOS.json [RESULTADOS.json ...]
    uv run python -m scripts.evals.calibrar           # después de llenar evals/calibracion.md

`--generar` escribe `evals/calibracion.md` (sin el veredicto del juez, para no sesgarte) y
guarda los veredictos aparte en `evals/calibracion-juez.json`. Elige respuestas con puntajes
bajos y altos, de varias categorías. Sin `--generar`, lee tus calificaciones ("bien" o "mal")
y calcula el % de acuerdo y la lista de desacuerdos.
"""

import argparse
import json
import re
import statistics
import sys
from pathlib import Path

from scripts.evals.casos import load_cases
from scripts.evals.juez import sources_text
from scripts.evals.metricas import answer, ratio

CALIBRATION_MD = Path("evals/calibracion.md")
CALIBRATION_JSON = Path("evals/calibracion-juez.json")
SIZE = 10
RATING_RE = re.compile(r"^\*\*Tu calificación:\*\*\s*(\S+)", re.M)
MAX_SOURCES_CHARS = 2500


def pick(records: list[dict], size: int = SIZE) -> list[dict]:
    """La mitad con los puntajes más bajos y la mitad con los más altos, sin repetir caso."""
    judged = [r for r in records if (r.get("juez") or {}).get("puntajes")]
    judged.sort(key=lambda r: (statistics.mean(r["juez"]["puntajes"].values()), r["id"]))
    chosen: list[dict] = []
    low, high = judged, list(reversed(judged))
    for source in [low, high] * size:
        for record in source:
            if len(chosen) >= size:
                return chosen
            if all(record["id"] != c["id"] for c in chosen):
                chosen.append(record)
                break
    return chosen


def render(chosen: list[dict], questions: dict[str, str]) -> str:
    lines = [
        "# Calibración del juez",
        "",
        "Califica cada respuesta como lo haría un ingeniero de mantenimiento revisando el trabajo",
        "del copiloto: **bien** si la darías por buena (fiel a las fuentes, completa, segura y en",
        "el idioma de la pregunta) o **mal** si no. Escribe `bien` o `mal` después de",
        '"Tu calificación:" y una línea de por qué. Luego corre',
        "`uv run python -m scripts.evals.calibrar` para ver el % de acuerdo con el juez.",
        "",
        "El veredicto del juez no está aquí (está en `calibracion-juez.json`) para no sesgarte.",
        "",
    ]
    for number, record in enumerate(chosen, start=1):
        previous = "".join(f"> (turno previo) {t['mensaje']}\n>\n" for t in record["turnos"][:-1])
        sources = sources_text(record)
        if len(sources) > MAX_SOURCES_CHARS:
            sources = sources[:MAX_SOURCES_CHARS] + "\n[...recortado]"
        lines += [
            f"## C{number:02d} · {record['id']} · {record['objetivo']}-{record['modelo']}",
            "",
            f"{previous}> **Pregunta:** {questions[record['id']]}",
            "",
            "**Respuesta del copiloto:**",
            "",
            answer(record).strip() or "(vacía)",
            "",
            "<details><summary>Fuentes que tuvo el copiloto</summary>",
            "",
            "```",
            sources,
            "```",
            "",
            "</details>",
            "",
            "**Tu calificación:** pendiente",
            "",
            "**Por qué:** ",
            "",
        ]
    return "\n".join(lines)


def agreement(markdown: str, verdicts: list[dict]) -> tuple[int, int, list[str]]:
    """(coincidencias, calificadas, desacuerdos) entre tus calificaciones y el juez."""
    ratings = RATING_RE.findall(markdown)
    matches, rated, disagreements = 0, 0, []
    for number, (rating, verdict) in enumerate(zip(ratings, verdicts, strict=False), start=1):
        rating = rating.strip().lower()
        if rating not in {"bien", "mal"}:
            continue
        rated += 1
        judge_says = "bien" if verdict["bien"] else "mal"
        if rating == judge_says:
            matches += 1
        else:
            disagreements.append(
                f"C{number:02d} {verdict['id']}: tú {rating}, juez {judge_says} "
                f"({verdict['puntajes']})"
            )
    return matches, rated, disagreements


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Calibración del juez")
    parser.add_argument("--generar", nargs="+", type=Path, help="resultados crudos (JSON)")
    args = parser.parse_args(argv)
    sys.stdout.reconfigure(encoding="utf-8")
    if args.generar:
        records = []
        for path in args.generar:
            records += json.loads(path.read_text("utf-8")).values()
        chosen = pick(records)
        questions = {c.id: c.pregunta for c in load_cases()}
        CALIBRATION_MD.write_text(render(chosen, questions), "utf-8")
        verdicts = [
            {"id": r["id"], "corrida": f"{r['objetivo']}-{r['modelo']}", **r["juez"]}
            for r in chosen
        ]
        CALIBRATION_JSON.write_text(json.dumps(verdicts, ensure_ascii=False, indent=1), "utf-8")
        print(f"{CALIBRATION_MD}: {len(chosen)} respuestas para calificar.")
        return 0
    verdicts = json.loads(CALIBRATION_JSON.read_text("utf-8"))
    matches, rated, disagreements = agreement(CALIBRATION_MD.read_text("utf-8"), verdicts)
    if rated == 0:
        print("Aún no hay calificaciones (escribe bien o mal en evals/calibracion.md).")
        return 1
    print(f"Acuerdo con el juez: {ratio(matches, rated)}")
    for line in disagreements:
        print(f"  - {line}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
