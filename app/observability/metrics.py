"""Feedback 👍/👎 y métricas agregadas de la bitácora (para la página Métricas).

Las métricas son solo lectura sobre `bitacora_llm` y `feedback`. La única escritura es el voto:
un INSERT ... ON CONFLICT DO UPDATE ("upsert": si ya hay voto para ese trace id, se reemplaza).
"""

from datetime import date, datetime
from uuid import UUID

import psycopg
from pydantic import BaseModel


class Feedback(BaseModel):
    trace_id: str
    conversacion_id: UUID | None
    valor: int
    comentario: str | None
    creado_en: datetime
    actualizado_en: datetime


class Summary(BaseModel):
    preguntas: int  # trazas distintas (una petición = una pregunta)
    llamadas: int
    costo_usd: float
    costo_por_pregunta_usd: float
    latencia_p50_ms: float | None  # por pregunta: suma de las llamadas a Claude de la traza
    latencia_p95_ms: float | None
    cache_lectura_pct: float  # % de los tokens de entrada que se leyeron de la caché
    errores: int


class DayRow(BaseModel):
    dia: date
    preguntas: int
    costo_usd: float
    latencia_p95_ms: float | None


class GroupRow(BaseModel):
    nombre: str
    preguntas: int
    llamadas: int
    costo_usd: float


class IterationsRow(BaseModel):
    trace_id: str
    endpoint: str
    pregunta: str | None
    iteraciones: int
    llamadas: int
    costo_usd: float
    creado_en: datetime


class NegativeRow(BaseModel):
    trace_id: str
    comentario: str | None
    pregunta: str | None
    actualizado_en: datetime


class FeedbackSummary(BaseModel):
    positivos: int
    negativos: int
    ultimos_negativos: list[NegativeRow]


class Metrics(BaseModel):
    dias: int
    resumen: Summary
    por_dia: list[DayRow]
    por_modelo: list[GroupRow]
    por_endpoint: list[GroupRow]
    mas_iteraciones: list[IterationsRow]
    feedback: FeedbackSummary


# Una fila por traza: así p50/p95 y el costo por pregunta se miden por pregunta y no por llamada.
# `percentile_cont` interpola el percentil dentro del grupo ordenado (p95 = el 95 % tarda menos).
TRACES_CTE = """
with trazas as (
    select trace_id,
           min(endpoint) as endpoint,
           min(creado_en) as creado_en,
           max(pregunta) as pregunta,
           count(*) as llamadas,
           coalesce(max(iteracion), count(*)) as iteraciones,
           sum(latencia_ms) as latencia_ms,
           sum(costo_usd) as costo_usd
    from bitacora_llm
    where creado_en >= now() - make_interval(days => %(dias)s)
    group by trace_id
)
"""

SUMMARY_SQL = (
    TRACES_CTE
    + """
select (select count(*) from trazas) as preguntas,
       coalesce(sum(b.llamadas), 0) as llamadas,
       coalesce(sum(b.costo_usd), 0) as costo_usd,
       coalesce(sum(b.cache_lectura), 0) as cache_lectura,
       coalesce(sum(b.tokens_entrada), 0) as tokens_entrada,
       coalesce(sum(b.errores), 0) as errores,
       (select percentile_cont(0.5) within group (order by latencia_ms) from trazas) as p50,
       (select percentile_cont(0.95) within group (order by latencia_ms) from trazas) as p95
from (
    select 1 as llamadas, costo_usd, cache_lectura, tokens_entrada,
           (error is not null)::int as errores
    from bitacora_llm
    where creado_en >= now() - make_interval(days => %(dias)s)
) b
"""
)

BY_DAY_SQL = (
    TRACES_CTE
    + """
select creado_en::date as dia,
       count(*) as preguntas,
       sum(costo_usd) as costo_usd,
       percentile_cont(0.95) within group (order by latencia_ms) as latencia_p95_ms
from trazas
group by 1
order by 1
"""
)

GROUP_SQL = """
select {columna} as nombre,
       count(distinct trace_id) as preguntas,
       count(*) as llamadas,
       sum(costo_usd) as costo_usd
from bitacora_llm
where creado_en >= now() - make_interval(days => %(dias)s)
group by 1
order by costo_usd desc
"""

ITERATIONS_SQL = (
    TRACES_CTE
    + """
select trace_id, endpoint, pregunta, iteraciones, llamadas, costo_usd, creado_en
from trazas
order by iteraciones desc, llamadas desc, creado_en desc
limit %(limite)s
"""
)

FEEDBACK_SQL = """
select coalesce(sum((valor = 1)::int), 0) as positivos,
       coalesce(sum((valor = -1)::int), 0) as negativos
from feedback
where actualizado_en >= now() - make_interval(days => %(dias)s)
"""

NEGATIVE_SQL = """
select f.trace_id, f.comentario, f.actualizado_en,
       (select max(b.pregunta) from bitacora_llm b where b.trace_id = f.trace_id) as pregunta
from feedback f
where f.valor = -1 and f.actualizado_en >= now() - make_interval(days => %(dias)s)
order by f.actualizado_en desc
limit %(limite)s
"""

UPSERT_SQL = """
insert into feedback (trace_id, conversacion_id, valor, comentario)
values (%s, %s, %s, %s)
on conflict (trace_id) do update
   set valor = excluded.valor,
       comentario = excluded.comentario,
       conversacion_id = coalesce(excluded.conversacion_id, feedback.conversacion_id),
       actualizado_en = now()
returning *
"""


class ObservabilityRepository:
    def __init__(self, conn: psycopg.Connection) -> None:
        self.conn = conn

    def save_feedback(
        self, trace_id: str, conversacion_id: UUID | None, valor: int, comentario: str | None
    ) -> Feedback:
        row = self.conn.execute(
            UPSERT_SQL, (trace_id, conversacion_id, valor, comentario)
        ).fetchone()
        return Feedback(**row)

    def metrics(self, dias: int, limite: int = 5) -> Metrics:
        params = {"dias": dias, "limite": limite}
        s = self.conn.execute(SUMMARY_SQL, params).fetchone()
        preguntas = int(s["preguntas"])
        costo = float(s["costo_usd"])
        tokens_entrada = int(s["tokens_entrada"])
        summary = Summary(
            preguntas=preguntas,
            llamadas=int(s["llamadas"]),
            costo_usd=round(costo, 6),
            costo_por_pregunta_usd=round(costo / preguntas, 6) if preguntas else 0.0,
            latencia_p50_ms=s["p50"],
            latencia_p95_ms=s["p95"],
            cache_lectura_pct=(
                round(100 * int(s["cache_lectura"]) / tokens_entrada, 1) if tokens_entrada else 0.0
            ),
            errores=int(s["errores"]),
        )
        f = self.conn.execute(FEEDBACK_SQL, params).fetchone()
        return Metrics(
            dias=dias,
            resumen=summary,
            por_dia=[DayRow(**r) for r in self.conn.execute(BY_DAY_SQL, params)],
            por_modelo=self._groups("modelo", params),
            por_endpoint=self._groups("endpoint", params),
            mas_iteraciones=[IterationsRow(**r) for r in self.conn.execute(ITERATIONS_SQL, params)],
            feedback=FeedbackSummary(
                positivos=int(f["positivos"]),
                negativos=int(f["negativos"]),
                ultimos_negativos=[
                    NegativeRow(**r) for r in self.conn.execute(NEGATIVE_SQL, params)
                ],
            ),
        )

    def _groups(self, column: str, params: dict) -> list[GroupRow]:
        # `column` es una constante del código ("modelo" o "endpoint"), nunca viene del usuario.
        query = GROUP_SQL.format(columna=column)
        return [GroupRow(**r) for r in self.conn.execute(query, params)]
