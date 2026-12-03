"""El estado del grafo: lo que comparten los nodos y lo que guarda el checkpointer.

Solo lleva datos que se pueden serializar (dicts, listas, textos, números): el checkpointer
lo guarda en Postgres en cada paso. Las dependencias (cliente de Claude, repositorios,
presupuesto) van aparte, en el contexto de ejecución (`deps.py`).

`Annotated[list, operator.add]` es un *reducer*: cuando dos nodos que corren en paralelo
escriben el mismo campo, LangGraph junta las dos listas en vez de quedarse con una.
"""

import operator
from typing import Annotated, Any, TypedDict


class GraphState(TypedDict, total=False):
    # Entrada del turno
    mensaje: str  # lo que escribió el usuario
    # Router
    consulta: str  # la pregunta reescrita para entenderse sola (sin el historial)
    intenciones: list[str]  # "manual", "historial", "orden"
    equipo_codigo: str | None
    fuera_de_tema: bool
    pide_orden: bool  # router dijo "orden" Y el código detectó que el usuario la pidió
    # Sub-agentes (en paralelo: se juntan con el reducer)
    hallazgos: Annotated[list[dict[str, Any]], operator.add]
    # Síntesis y órdenes
    respuesta: str
    citas: list[dict[str, Any]]
    propuesta: dict[str, Any] | None
    orden: dict[str, Any] | None
    revision: dict[str, Any]
    # Costo de cada nodo del turno (también se junta en paralelo)
    por_nodo: Annotated[list[dict[str, Any]], operator.add]
    # Memoria entre turnos: [{pregunta, consulta, respuesta}], la reemplaza el último nodo
    turnos: list[dict[str, Any]]
