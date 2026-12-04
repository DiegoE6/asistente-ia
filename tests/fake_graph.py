"""Claude falso para el grafo: un guion POR AGENTE (router, manual, historial, ordenes,
sintesis), elegido por el system prompt de cada llamada.

Con un solo guion compartido no se puede: el manual y el historial corren en paralelo, en
hilos, y se "comerían" el guion en desorden. También permite un retraso por agente, para
probar que el paralelo de verdad corre al mismo tiempo.
"""

import copy
import json
import threading
import time
from typing import Any

from anthropic.types import Message

from app.llm.prompts import (
    HISTORY_AGENT_PROMPT,
    MANUAL_AGENT_PROMPT,
    ORDERS_AGENT_PROMPT,
    ROUTER_PROMPT,
    SYNTHESIS_PROMPT,
    load_prompt,
)
from tests.fake_agent import FakeAgentStream, Step, reply, text

AGENTS = {
    ROUTER_PROMPT: "router",
    MANUAL_AGENT_PROMPT: "manual",
    HISTORY_AGENT_PROMPT: "historial",
    ORDERS_AGENT_PROMPT: "ordenes",
    SYNTHESIS_PROMPT: "sintesis",
}


def route(
    *intenciones: str,
    equipo: str | None = None,
    fuera_de_tema: bool = False,
    consulta: str = "consulta reescrita",
) -> Message:
    """Respuesta del router (JSON de la salida estructurada)."""
    decision = {
        "intenciones": list(intenciones),
        "equipo_codigo": equipo,
        "fuera_de_tema": fuera_de_tema,
        "consulta": consulta,
    }
    return reply(text(json.dumps(decision)), input_tokens=800, output_tokens=60)


class _Manager:
    def __init__(self, owner: "FakeGraphMessages", kwargs: dict) -> None:
        self.owner = owner
        self.kwargs = kwargs

    def __enter__(self) -> FakeAgentStream:
        return FakeAgentStream(self.owner.next_message(self.kwargs))

    def __exit__(self, *exc_info) -> None:
        return None


class FakeGraphMessages:
    def __init__(self) -> None:
        self.scripts: dict[str, list[Step]] = {name: [] for name in AGENTS.values()}
        self.calls: dict[str, list[dict]] = {name: [] for name in AGENTS.values()}
        self.delays: dict[str, float] = {}
        self._lock = threading.Lock()

    def _agent(self, system: str | list[dict]) -> str:
        if isinstance(system, list):  # con prompt caching el system llega como bloque
            system = "".join(block["text"] for block in system)
        for version, name in AGENTS.items():
            if system == load_prompt(version).texto:
                return name
        raise AssertionError("System prompt desconocido")

    def next_message(self, kwargs: dict[str, Any]) -> Message:
        agent = self._agent(kwargs["system"])
        with self._lock:
            self.calls[agent].append(copy.deepcopy(kwargs))
            if not self.scripts[agent]:
                raise AssertionError(f"El guion de '{agent}' se acabó")
            step = self.scripts[agent].pop(0)
        if self.delays.get(agent):
            time.sleep(self.delays[agent])
        if isinstance(step, Exception):
            raise step
        return step(kwargs) if callable(step) else step

    def create(self, **kwargs) -> Message:
        return self.next_message(kwargs)

    def stream(self, **kwargs) -> _Manager:
        return _Manager(self, kwargs)


class FakeGraphClient:
    def __init__(self) -> None:
        self.messages = FakeGraphMessages()

    def script(self, **steps: list[Step]) -> None:
        for agent, items in steps.items():
            self.messages.scripts[agent] = list(items)

    def calls(self, agent: str) -> list[dict]:
        return self.messages.calls[agent]
