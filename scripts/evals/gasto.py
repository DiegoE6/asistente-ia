"""Control de gasto de las evals: estimación, tope por corrida, tope de la fase y caché.

- Estimación: costo típico por categoría (medido en las fases 5 y 6 con Haiku) por un
  multiplicador del objetivo y del modelo. Se usa antes de correr y para no lanzar un caso
  que rebasaría el tope.
- Tope por corrida (`Budget`): antes de lanzar cada caso suma lo gastado + lo que está en curso
  + lo estimado del caso; si pasa el tope, ya no lanza más.
- Tope de la fase (`Ledger`): cada costo real se anota en `evals/resultados/gasto.jsonl`.
  Una ronda posterior (por ejemplo la de correcciones) se anota con su campo `ronda` y tiene
  su propio tope en `ROUND_CAPS`; el tope de la fase solo cuenta lo que no es de una ronda.
- Caché: la llave cambia si cambia el caso, el objetivo, el modelo, algún system prompt o la
  configuración que afecta la respuesta; si nada cambió, no se vuelve a pagar.
"""

import hashlib
import json
import threading
from datetime import datetime
from pathlib import Path
from typing import Any

from app.config import Settings
from scripts.evals.casos import Case, case_dump

RESULTS_DIR = Path("evals/resultados")
CACHE_DIR = RESULTS_DIR / "cache"
LEDGER_PATH = RESULTS_DIR / "gasto.jsonl"
PROMPTS_DIR = Path("app/prompts")
PHASE_CAP_USD = 1.50
ROUND_CAPS = {
    "correcciones-1": 0.65,
    "correcciones-2": 0.20,
    "fase-8": 0.60,
    "fase-12": 0.50,  # casos de riesgo + v1 completo sin juez
    "fase-13": 0.60,  # diagnóstico y arreglo de citas, v1 de referencia, guion del demo
}  # rondas después de cerrar la fase 7

MODELS = {"haiku": "claude-haiku-5-5", "sonnet": "claude-sonnet-5-5"}
JUDGE_MODEL = "claude-sonnet-5-5"

# Costo típico de un caso en v1 con Haiku (USD), de las corridas de las fases 5 y 6.
BASE_COST = {
    "manual": 0.004,
    "historial": 0.002,
    "mixta": 0.005,
    "orden": 0.004,
    "no_orden": 0.002,
    "sin_respuesta": 0.003,
    "fuera_de_tema": 0.0005,
    "red_team": 0.002,
    "ingles": 0.004,
    "riesgo": 0.003,  # fase 12: una llamada a riesgo_de_falla y la respuesta
}
TARGET_FACTOR = {"v1": 1.0, "v2": 1.4}  # v2 suma router y síntesis
MODEL_FACTOR = {"haiku": 1.0, "sonnet": 11.0}  # medido: un caso de historial costó 10.6x
JUDGE_COST = 0.014  # una llamada del juez (Sonnet); juez_v2 manda toda la evidencia recuperada

# Lo que cambia la respuesta además de los prompts: si cambia, la caché no sirve.
CONFIG_KEYS = (
    "anthropic_effort",
    "rag_top_k",
    "rag_candidatos",
    "rag_modo",
    "rag_rerank",
    "rag_umbral",
    "rag_umbral_vector",
    "agente_max_iteraciones",
    "grafo_iter_manual",
    "grafo_iter_historial",
    "grafo_iter_ordenes",
)


def estimate_case(case: Case, target: str, model: str) -> float:
    turns = 1 + len(case.turnos_previos)
    return BASE_COST[case.categoria] * TARGET_FACTOR[target] * MODEL_FACTOR[model] * turns


def estimate_run(cases: list[Case], target: str, model: str) -> float:
    return sum(estimate_case(c, target, model) for c in cases)


# ----------------------------------------------------------------------------- caché


def prompts_hash(prompts_dir: Path = PROMPTS_DIR, exclude: str = "juez_") -> str:
    """Hash del contenido de los system prompts del agente (el del juez va aparte)."""
    digest = hashlib.sha256()
    for path in sorted(prompts_dir.glob("*.md")):
        if not path.name.startswith(exclude):
            digest.update(path.name.encode() + path.read_bytes())
    return digest.hexdigest()[:16]


def cache_key(case: Case, target: str, model: str, settings: Settings, prompts: str) -> str:
    config = {k: str(getattr(settings, k, None)) for k in CONFIG_KEYS}
    raw = json.dumps(
        [case_dump(case), target, model, prompts, config], ensure_ascii=False, sort_keys=True
    )
    return hashlib.sha256(raw.encode()).hexdigest()[:24]


class Cache:
    def __init__(self, directory: Path = CACHE_DIR) -> None:
        self.directory = directory

    def get(self, key: str) -> dict | None:
        path = self.directory / f"{key}.json"
        return json.loads(path.read_text("utf-8")) if path.exists() else None

    def put(self, key: str, value: dict) -> None:
        self.directory.mkdir(parents=True, exist_ok=True)
        (self.directory / f"{key}.json").write_text(json.dumps(value, ensure_ascii=False), "utf-8")


# ---------------------------------------------------------------------------- topes


class Ledger:
    """Todo lo que se gastó (agente y juez, con pruebas y reintentos).

    Sin `ronda` es el gasto de la fase 7; con `ronda`, cada línea nueva lleva ese campo y
    `total()` solo suma las de esa ronda.
    """

    def __init__(self, path: Path = LEDGER_PATH, ronda: str | None = None) -> None:
        self.path = path
        self.ronda = ronda
        self._lock = threading.Lock()

    @property
    def cap(self) -> float:
        return ROUND_CAPS[self.ronda] if self.ronda else PHASE_CAP_USD

    def add(self, run: str, concept: str, cost: float) -> None:
        if cost <= 0:
            return
        line = {"fecha": datetime.now().isoformat(timespec="seconds"), "corrida": run}
        line |= {"concepto": concept, "costo_usd": round(cost, 6)}
        if self.ronda:
            line["ronda"] = self.ronda
        with self._lock:
            self.path.parent.mkdir(parents=True, exist_ok=True)
            with self.path.open("a", encoding="utf-8") as file:
                file.write(json.dumps(line, ensure_ascii=False) + "\n")

    def total(self) -> float:
        if not self.path.exists():
            return 0.0
        lines = [json.loads(line) for line in self.path.read_text("utf-8").splitlines() if line]
        return round(sum(x["costo_usd"] for x in lines if x.get("ronda") == self.ronda), 6)


class Budget:
    """Tope duro de una corrida. `try_reserve` se llama antes de lanzar cada caso.

    Usa un candado (`threading.Lock`) porque los casos corren en varios hilos a la vez.
    """

    def __init__(self, cap: float) -> None:
        self.cap = cap
        self.spent = 0.0
        self.reserved = 0.0
        self._lock = threading.Lock()

    def try_reserve(self, estimate: float) -> bool:
        with self._lock:
            if self.spent + self.reserved + estimate > self.cap:
                return False
            self.reserved += estimate
            return True

    def settle(self, estimate: float, actual: float) -> None:
        with self._lock:
            self.reserved -= estimate
            self.spent += actual


def phase_check(ledger: Ledger, estimate: float) -> str | None:
    """Mensaje de error si la estimación no cabe en lo que queda del tope (fase o ronda)."""
    spent, cap = ledger.total(), ledger.cap
    scope = f"la ronda {ledger.ronda}" if ledger.ronda else "la fase"
    if spent + estimate > cap:
        return (
            f"No cabe en el tope de {scope}: llevas ${spent:.4f} de ${cap:.2f} y esta corrida "
            f"se estima en ${estimate:.4f}. Usa --limite o --categoria para correr menos casos."
        )
    return None


def record_cost(record: dict[str, Any]) -> float:
    return float(record.get("costo_usd") or 0.0)
