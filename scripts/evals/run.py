"""Corre las evals contra el agente real y escribe el reporte.

    uv run python -m scripts.evals.run --objetivo v1 --modelo haiku
    uv run python -m scripts.evals.run --objetivo v2 --modelo haiku --categoria manual,mixta
    uv run python -m scripts.evals.run --objetivo v1 --modelo haiku --juez  # solo paga el juez

Cuesta dinero: estima antes, pide confirmación si pasa de $0.10 (o `--si`), se detiene al
llegar a `--presupuesto` y no arranca si no cabe en el tope de la fase ($1.50). Lo que ya se
corrió con los mismos prompts y configuración sale de la caché sin pagar.
Necesita Postgres levantado (`docker compose up -d db`) y ANTHROPIC_API_KEY en `.env`.
"""

import argparse
import json
import sys
import threading
from concurrent.futures import FIRST_COMPLETED, Future, ThreadPoolExecutor, wait
from datetime import date
from pathlib import Path
from typing import Any

import anthropic
from fastapi.testclient import TestClient

from app.main import app
from scripts.evals.casos import Case, expected_values, load_cases, select_cases
from scripts.evals.ejecutar import plant_hash, prepare, run_case, search_ranks
from scripts.evals.evidencia import collect
from scripts.evals.gasto import (
    JUDGE_COST,
    RESULTS_DIR,
    ROUND_CAPS,
    Budget,
    Cache,
    Ledger,
    cache_key,
    estimate_case,
    phase_check,
    prompts_hash,
)
from scripts.evals.juez import judge, judge_key
from scripts.evals.reporte import render, summarize

REPORTS_DIR = Path("evals/reportes")
CONFIRM_USD = 0.10


def parse_args(argv: list[str] | None = None) -> argparse.Namespace:
    parser = argparse.ArgumentParser(description="Evals del copiloto (fase 7)")
    parser.add_argument("--objetivo", choices=["v1", "v2"], required=True)
    parser.add_argument("--modelo", choices=["haiku", "sonnet"], default="haiku")
    parser.add_argument("--categoria", help="categorías separadas por coma")
    parser.add_argument("--casos", help="ids separados por coma")
    parser.add_argument("--limite", type=int)
    parser.add_argument("--presupuesto", type=float, default=0.50, help="tope del agente (USD)")
    parser.add_argument("--presupuesto-juez", type=float, default=0.50)
    parser.add_argument("--paralelo", type=int, default=3)
    parser.add_argument("--juez", action="store_true", help="califica con Sonnet 5.5")
    parser.add_argument("--sin-cache", action="store_true")
    parser.add_argument("--si", action="store_true", help="no pedir confirmación")
    parser.add_argument("--nombre", help="sufijo del reporte (por ejemplo 'humo')")
    parser.add_argument("--ronda", choices=sorted(ROUND_CAPS), help="gasto con su propio tope")
    return parser.parse_args(argv)


def run_limited(
    items: list[Any],
    work,
    estimate,
    budget: Budget,
    parallel: int,
    on_done,
) -> list[Any]:
    """Corre `work(item)` con a lo más `parallel` a la vez. Antes de lanzar cada uno reserva su
    costo estimado; si ya no cabe en el tope, no lanza más. Regresa los que quedaron sin correr.

    `ThreadPoolExecutor` corre funciones en hilos; `wait(..., FIRST_COMPLETED)` espera a que
    termine cualquiera para lanzar el siguiente.
    """
    pending = list(items)
    running: dict[Future, tuple[Any, float]] = {}
    skipped: list[Any] = []
    with ThreadPoolExecutor(max_workers=parallel) as pool:
        while pending or running:
            while pending and len(running) < parallel:
                item = pending[0]
                cost = estimate(item)
                if not budget.try_reserve(cost):
                    skipped += pending
                    pending.clear()
                    break
                pending.pop(0)
                running[pool.submit(work, item)] = (item, cost)
            if not running:
                break
            done, _ = wait(running, return_when=FIRST_COMPLETED)
            for future in done:
                item, cost = running.pop(future)
                result = future.result()
                budget.settle(cost, float(result.get("costo_usd") or 0.0))
                on_done(item, result)
    return skipped


def main(argv: list[str] | None = None) -> int:
    args = parse_args(argv)
    categories = args.categoria.split(",") if args.categoria else None
    ids = args.casos.split(",") if args.casos else None
    cases = select_cases(load_cases(), categories, ids, args.limite)
    if not cases:
        print("No hay casos con esos filtros.")
        return 1

    settings = prepare(args.modelo)
    today = date.today().isoformat()
    run_name = f"{today}-{args.objetivo}-{args.modelo}" + (f"-{args.nombre}" if args.nombre else "")
    prompts = prompts_hash()
    cache, ledger = Cache(), Ledger(ronda=args.ronda)
    keys = {c.id: cache_key(c, args.objetivo, args.modelo, settings, prompts) for c in cases}
    records: dict[str, dict] = {}
    if not args.sin_cache:
        for case in cases:
            cached = cache.get(keys[case.id])
            if cached:
                records[case.id] = cached
    to_run = [c for c in cases if c.id not in records]

    def agent_estimate(case: Case) -> float:
        return estimate_case(case, args.objetivo, args.modelo)

    to_judge = [c for c in cases if c.judged] if args.juez else []
    estimate = sum(agent_estimate(c) for c in to_run) + JUDGE_COST * len(to_judge)
    print(
        f"{run_name}: {len(cases)} casos ({len(records)} en caché, {len(to_run)} por correr"
        f"{f', {len(to_judge)} para el juez' if to_judge else ''}). "
        f"Estimado: ${estimate:.4f} USD. Gastado: ${ledger.total():.4f} de ${ledger.cap:.2f}."
    )
    problem = phase_check(ledger, estimate)
    if problem:
        print(problem)
        return 1
    confirm = estimate > CONFIRM_USD and not args.si
    if confirm and input("¿Continuar? [s/N] ").strip().lower() not in {"s", "si", "sí"}:
        return 1

    before = plant_hash()
    local = threading.local()  # un TestClient por hilo

    def client() -> TestClient:
        if not hasattr(local, "client"):
            local.client = TestClient(app)
        return local.client

    def work(case: Case) -> dict:
        record = run_case(client(), case, args.objetivo, args.modelo)
        record["evidencia"] = collect(settings.database_url, record)  # para el juez
        return record

    def done(case: Case, record: dict) -> None:
        ledger.add(run_name, case.id, record["costo_usd"])
        records[case.id] = record
        if not record.get("error"):
            cache.put(keys[case.id], record)
        status = record.get("error") or "ok"
        print(f"  {case.id:<8} {status:<14} ${record['costo_usd']:.6f}  {record['segundos']:.1f} s")

    skipped = run_limited(
        to_run, work, agent_estimate, Budget(args.presupuesto), args.paralelo, done
    )
    if skipped:
        print(f"Tope de ${args.presupuesto:.2f} alcanzado: {len(skipped)} casos sin correr.")

    if args.juez:
        judge_records(settings, cases, records, cache, ledger, run_name, args)

    expected = {c.id: expected_values(c) for c in cases}
    ranks = search_ranks(settings, [c for c in cases if c.categoria == "manual"])
    meta = {
        "fecha": today,
        "objetivo": args.objetivo,
        "modelo": args.modelo,
        "prompts": prompts,
        "paralelo": args.paralelo,
        "costo_agente": round(sum(r["costo_usd"] for r in records.values()), 6),
        "costo_juez": round(
            sum((r.get("juez") or {}).get("costo_usd", 0.0) for r in records.values()), 6
        ),
        "planta_sin_cambios": before == plant_hash(),
        "omitidos": [c.id for c in skipped],
    }
    summary = summarize(cases, records, expected, ranks, meta)

    RESULTS_DIR.mkdir(parents=True, exist_ok=True)
    REPORTS_DIR.mkdir(parents=True, exist_ok=True)
    (RESULTS_DIR / f"{run_name}.json").write_text(
        json.dumps(records, ensure_ascii=False, indent=1), "utf-8"
    )
    (REPORTS_DIR / f"{run_name}.json").write_text(
        json.dumps(summary, ensure_ascii=False, indent=1), "utf-8"
    )
    (REPORTS_DIR / f"{run_name}.md").write_text(render(summary), "utf-8")
    print(f"Reporte: {REPORTS_DIR / run_name}.md")
    print(f"Gastado: ${ledger.total():.6f} de ${ledger.cap:.2f} USD")
    return 0


def judge_records(settings, cases, records, cache, ledger, run_name, args) -> None:
    """Califica con el juez los casos que lo necesitan (con caché propia y su propio tope)."""
    api = anthropic.Anthropic(
        api_key=settings.anthropic_api_key.get_secret_value(),
        max_retries=settings.anthropic_max_retries,
        timeout=120,
    )
    eligible = [c for c in cases if c.judged and c.id in records and not records[c.id]["error"]]
    pending = []
    for case in eligible:
        key = judge_key(case, records[case.id])
        cached = None if args.sin_cache else cache.get(key)
        if cached:
            records[case.id]["juez"] = cached
        else:
            pending.append((case, key))

    def work(item) -> dict:
        case, _ = item
        try:
            return judge(api, settings, case, records[case.id])
        except anthropic.AnthropicError as exc:
            return {"error": type(exc).__name__, "costo_usd": 0.0}

    def done(item, verdict: dict) -> None:
        case, key = item
        ledger.add(run_name, f"juez {case.id}", verdict["costo_usd"])
        records[case.id]["juez"] = verdict
        if "error" not in verdict:
            cache.put(key, verdict)
        print(f"  juez {case.id:<8} {verdict.get('puntajes') or verdict.get('error')}")

    skipped = run_limited(
        pending,
        work,
        lambda _: JUDGE_COST,
        Budget(args.presupuesto_juez),
        args.paralelo,
        done,
    )
    if skipped:
        print(f"Tope del juez alcanzado: {len(skipped)} casos sin calificar.")


if __name__ == "__main__":
    sys.exit(main())
