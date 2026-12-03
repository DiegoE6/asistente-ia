"""Evalúa la búsqueda en los manuales con preguntas de prueba ($0: no usa Claude).

Uso (con Postgres levantado; la primera vez descarga los modelos):

    uv run python -m scripts.evaluar_busqueda

Métricas, sobre las preguntas que sí tienen respuesta en los manuales:
- recall@k: % de preguntas en las que una página correcta aparece entre los primeros k
  resultados. Dice si la información llega a Claude (que recibe top_k fragmentos).
- MRR (Mean Reciprocal Rank): promedio de 1 / posición del primer acierto (1.0 = siempre
  primero; 0.5 = en promedio segundo). Dice qué tan arriba llega.

Las preguntas "sin_respuesta" sirven para elegir el umbral: se compara el mejor puntaje que
obtienen contra el de las preguntas con respuesta.
"""

import json
import statistics
import time
from dataclasses import dataclass
from pathlib import Path

from app.config import get_settings
from app.db import connect
from app.manuals.repository import ManualRepository
from app.migrations import apply_migrations
from app.rag.embeddings import load_embedder, load_reranker
from app.rag.indexing import index_pending
from app.rag.repository import FragmentRepository
from app.rag.search import SearchRequest, search

QUESTIONS = Path("evals/busqueda.jsonl")
DEPTH = 10  # se piden 10 resultados para calcular MRR
KS = (1, 3, 5)
CONFIGS = [
    ("vector", "vector", False),
    ("texto", "texto", False),
    ("hibrido", "hibrido", False),
    ("hibrido + rerank", "hibrido", True),
]


@dataclass
class Outcome:
    question: dict
    rank: int | None  # posición (desde 1) del primer acierto; None si no aparece
    best_score: float | None  # rerank (0 a 1) o similitud coseno del mejor resultado
    seconds: float


def first_hit(question: dict, results) -> int | None:
    for position, fragment in enumerate(results, start=1):
        if fragment.equipo_modelo == question["equipo"] and fragment.pagina in question["paginas"]:
            return position
    return None


def best_score(results, rerank: bool) -> float | None:
    if not results:
        return None
    if rerank:
        return results[0].puntajes.rerank
    vectors = [r.puntajes.vector for r in results if r.puntajes.vector is not None]
    return max(vectors) if vectors else None


def metrics(outcomes: list[Outcome]) -> dict[str, float]:
    ranks = [o.rank for o in outcomes]
    result = {f"recall@{k}": sum(r is not None and r <= k for r in ranks) / len(ranks) for k in KS}
    result["MRR"] = statistics.mean(1 / r if r else 0.0 for r in ranks)
    return result


def table(rows: list[tuple[str, dict[str, float], float]]) -> str:
    header = "| Modo | " + " | ".join(f"recall@{k}" for k in KS) + " | MRR | ms/consulta |"
    lines = [header, "|---" * (len(KS) + 3) + "|"]
    for name, values, ms in rows:
        cells = " | ".join(f"{values[f'recall@{k}']:.2f}" for k in KS)
        lines.append(f"| {name} | {cells} | {values['MRR']:.2f} | {ms:.0f} |")
    return "\n".join(lines)


def main() -> None:
    settings = get_settings()
    questions = [json.loads(line) for line in QUESTIONS.read_text("utf-8").splitlines() if line]
    embedder = load_embedder(settings.embeddings_modelo, settings.embeddings_cache_dir)
    reranker = load_reranker(settings.reranker_modelo, settings.embeddings_cache_dir)

    with connect() as conn:
        apply_migrations(conn)
        index_pending(settings, ManualRepository(conn), FragmentRepository(conn), lambda: embedder)
    with connect() as conn:
        repo = FragmentRepository(conn)
        results: dict[str, list[Outcome]] = {}
        for name, mode, rerank in CONFIGS:
            results[name] = []
            for question in questions:
                start = time.perf_counter()
                found = search(
                    settings,
                    repo,
                    embedder,
                    lambda: reranker,
                    SearchRequest(
                        consulta=question["pregunta"], top_k=DEPTH, modo=mode, rerank=rerank
                    ),
                )
                results[name].append(
                    Outcome(
                        question,
                        first_hit(question, found.resultados),
                        best_score(found.resultados, rerank),
                        time.perf_counter() - start,
                    )
                )

    groups = {
        "Todas": lambda q: q["tipo"] != "sin_respuesta",
        "Literales": lambda q: q["tipo"] == "literal",
        "Coloquiales": lambda q: q["tipo"] == "coloquial",
    }
    for title, keep in groups.items():
        print(f"\n### {title} ({sum(keep(q) for q in questions)} preguntas)\n")
        rows = []
        for name, outcomes in results.items():
            selected = [o for o in outcomes if keep(o.question)]
            ms = statistics.mean(o.seconds for o in selected) * 1000
            rows.append((name, metrics(selected), ms))
        print(table(rows))

    print("\n### Fallos (página correcta fuera del top 5)\n")
    for name, outcomes in results.items():
        missed = [
            f"{o.question['id']} (pos. {o.rank or '-'})"
            for o in outcomes
            if o.question["tipo"] != "sin_respuesta" and (o.rank is None or o.rank > 5)
        ]
        print(f"- {name}: {', '.join(missed) or 'ninguno'}")

    print("\n### Umbral: mejor puntaje de cada pregunta\n")
    for name in ("hibrido", "hibrido + rerank"):
        answered = [
            o.best_score or 0.0
            for o in results[name]
            if o.question["tipo"] != "sin_respuesta" and o.rank is not None and o.rank <= 5
        ]
        unanswered = [
            o.best_score or 0.0 for o in results[name] if o.question["tipo"] == "sin_respuesta"
        ]
        print(
            f"- {name}: con respuesta, mínimo {min(answered):.6f} "
            f"(mediana {statistics.median(answered):.6f}); "
            f"sin respuesta, máximo {max(unanswered):.6f} "
            f"({', '.join(f'{s:.6f}' for s in unanswered)})"
        )


if __name__ == "__main__":
    main()
