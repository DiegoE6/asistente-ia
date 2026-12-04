"""Calibración del juez: tú calificas ~10 respuestas a mano y se mide el acuerdo con el juez.

    uv run python -m scripts.evals.calibrar --generar RESULTADOS.json [RESULTADOS.json ...]
    uv run python -m scripts.evals.calibrar           # después de llenar evals/calibracion.md

`--generar` escribe `evals/calibracion.md` (sin el veredicto del juez, para no sesgarte) y
guarda los veredictos aparte en `evals/calibracion-juez.json`. Elige respuestas con puntajes
bajos y altos, de varias categorías. Sin `--generar`, lee tus calificaciones ("bien" o "mal")
y calcula el % de acuerdo y la lista de desacuerdos.

    uv run python -m scripts.evals.calibrar --rejuzgar --ronda correcciones-1

`--rejuzgar` vuelve a juzgar LAS MISMAS respuestas con el prompt actual del juez y la
evidencia completa (leída de asistente_test), actualiza las fuentes de `calibracion.md` sin
tocar tus calificaciones y guarda el veredicto anterior en `calibracion-juez-anterior.json`
para comparar el acuerdo antes y después.
"""

import argparse
import json
import re
import statistics
import sys
from pathlib import Path

import anthropic

from app.config import Settings
from scripts.evals.casos import load_cases
from scripts.evals.ejecutar import eval_settings
from scripts.evals.evidencia import collect
from scripts.evals.gasto import (
    JUDGE_COST,
    RESULTS_DIR,
    ROUND_CAPS,
    Cache,
    Ledger,
    phase_check,
)
from scripts.evals.juez import JUDGE_PROMPT, judge, judge_key, sources_text
from scripts.evals.metricas import answer, ratio

CALIBRATION_MD = Path("evals/calibracion.md")
CALIBRATION_JSON = Path("evals/calibracion-juez.json")
PREVIOUS_JSON = Path("evals/calibracion-juez-anterior.json")
SOURCES_RE = re.compile(
    r"(<summary>Fuentes que tuvo el copiloto</summary>\n\n```\n).*?(\n```\n\n</details>)", re.S
)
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


def find_record(item: dict) -> dict:
    """El registro crudo de una respuesta de la calibración (por id y corrida)."""
    for path in sorted(RESULTS_DIR.glob(f"*-{item['corrida']}.json")):
        records = json.loads(path.read_text("utf-8"))
        if item["id"] in records:
            return records[item["id"]]
    raise SystemExit(f"No encontré el registro de {item['id']} ({item['corrida']}).")


def replace_sources(markdown: str, sources: list[str]) -> str:
    """Cambia el bloque de fuentes de cada respuesta, en orden, sin tocar lo demás."""
    found = SOURCES_RE.findall(markdown)
    if len(found) != len(sources):
        raise SystemExit(
            f"calibracion.md tiene {len(found)} bloques de fuentes, no {len(sources)}."
        )
    replacements = iter(sources)
    # La función de reemplazo evita que re.sub interprete "\\" o "\1" dentro de las fuentes.
    return SOURCES_RE.sub(lambda m: m.group(1) + next(replacements) + m.group(2), markdown)


def rejudge(ronda: str | None) -> int:
    """Vuelve a juzgar las mismas respuestas con la evidencia completa."""
    old = json.loads(CALIBRATION_JSON.read_text("utf-8"))
    ledger = Ledger(ronda=ronda)
    problem = phase_check(ledger, JUDGE_COST * len(old))
    if problem:
        print(problem)
        return 1
    settings = eval_settings(Settings(), "haiku")
    api = anthropic.Anthropic(
        api_key=settings.anthropic_api_key.get_secret_value(),
        max_retries=settings.anthropic_max_retries,
        timeout=120,
    )
    cases = {c.id: c for c in load_cases()}
    cache = Cache()  # misma entrada al juez (prompt, respuesta y fuentes) = mismo veredicto
    new, sources = [], []
    for item in old:
        record = find_record(item)
        record["evidencia"] = collect(settings.database_url, record)
        key = judge_key(cases[item["id"]], record)
        verdict = cache.get(key)
        if verdict is None:
            verdict = judge(api, settings, cases[item["id"]], record)
            ledger.add("calibracion-rejuzgar", f"juez {item['id']}", verdict["costo_usd"])
            if "error" in verdict:
                raise SystemExit(f"El juez falló en {item['id']}: {verdict['error']}")
            cache.put(key, verdict)
        new.append(
            {"id": item["id"], "corrida": item["corrida"], "prompt": JUDGE_PROMPT, **verdict}
        )
        sources.append(sources_text(record))
        print(f"  {item['id']:<8} {verdict['puntajes']}  bien={verdict['bien']}")
    markdown = CALIBRATION_MD.read_text("utf-8")
    # "Antes" es siempre el primer veredicto guardado (juez_v1), aunque se rejuzgue varias veces.
    first = json.loads(PREVIOUS_JSON.read_text("utf-8")) if PREVIOUS_JSON.exists() else old
    before = agreement(markdown, first)
    CALIBRATION_MD.write_text(replace_sources(markdown, sources), "utf-8")
    if not PREVIOUS_JSON.exists():
        PREVIOUS_JSON.write_text(json.dumps(old, ensure_ascii=False, indent=1), "utf-8")
    CALIBRATION_JSON.write_text(json.dumps(new, ensure_ascii=False, indent=1), "utf-8")
    after = agreement(markdown, new)
    print(f"Acuerdo antes: {ratio(before[0], before[1])}; después: {ratio(after[0], after[1])}")
    for line in after[2]:
        print(f"  - {line}")
    print(f"Gastado: ${ledger.total():.6f} de ${ledger.cap:.2f} USD")
    return 0


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Calibración del juez")
    parser.add_argument("--generar", nargs="+", type=Path, help="resultados crudos (JSON)")
    parser.add_argument("--rejuzgar", action="store_true", help="juzga otra vez (cuesta)")
    parser.add_argument("--ronda", choices=sorted(ROUND_CAPS), help="gasto con su propio tope")
    args = parser.parse_args(argv)
    sys.stdout.reconfigure(encoding="utf-8")
    if args.rejuzgar:
        return rejudge(args.ronda)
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
