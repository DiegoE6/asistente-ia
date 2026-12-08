"""riesgo_de_falla: estimación de riesgo del modelo predictivo, en solo lectura (fase 12).

Sin `equipo` devuelve el ranking de la planta; con `equipo`, el detalle de ese equipo. Siempre
dice modelo, versión y fecha de corte (la fuente de la respuesta) y que es una estimación con
datos simulados. No escribe nada ni crea órdenes.
"""

from pydantic import BaseModel, Field

from app.agent.tools.base import Tool, ToolContext, ToolOutcome
from app.predictive.predict import EquipmentRisk, RiskReport, RiskUnavailable
from app.predictive.service import assess_source

RANKING_SIZE = 5  # equipos que ve el modelo en el ranking (los de mayor riesgo)


class RiskInput(BaseModel):
    equipo: str | None = Field(
        default=None,
        max_length=20,
        description="Código del equipo (por ejemplo EX-03). Vacío: ranking de toda la planta.",
    )


def _percent(value: float) -> str:
    return f"{value * 100:.0f} %"


def _line(position: int, risk: EquipmentRisk) -> str:
    factors = "; ".join(risk.factores)
    return (
        f"{position}. {risk.equipo} ({risk.nombre}, criticidad {risk.criticidad}): "
        f"{_percent(risk.probabilidad)}, nivel {risk.nivel}. "
        f"Fuera de lo normal para este equipo: {factors}"
    )


def _header(report: RiskReport) -> str:
    return (
        f"Modelo {report.version} ({report.modelo}), fecha de corte {report.fecha_corte}, "
        f"probabilidad de que se abra una correctiva en los próximos "
        f"{report.horizonte_dias} días.\nAviso: {report.aviso}\n"
        "Lo que sigue a cada equipo dice qué está fuera de lo normal en su propio historial; "
        "no es la explicación interna del modelo."
    )


def _event(report: RiskReport, equipos: list[EquipmentRisk]) -> dict[str, object]:
    return {
        "modelo": report.modelo,
        "version": report.version,
        "fecha_corte": report.fecha_corte,
        "horizonte_dias": report.horizonte_dias,
        "aviso": report.aviso,
        "total_equipos": len(report.equipos),
        "equipos": [
            {
                "lugar": report.equipos.index(e) + 1,
                "equipo": e.equipo,
                "nombre": e.nombre,
                "probabilidad": e.probabilidad,
                "nivel": e.nivel,
                "factores": e.factores,
            }
            for e in equipos
        ],
    }


def risk(params: RiskInput, context: ToolContext) -> ToolOutcome:
    try:
        report = assess_source(
            context.source, context.settings.data_dir, context.settings.riesgo_tiempo_max_s
        )
    except RiskUnavailable as exc:
        return ToolOutcome.error(str(exc))
    if params.equipo and params.equipo.strip():
        found = report.find(params.equipo)
        if found is None:
            codes = ", ".join(sorted(e.equipo for e in report.equipos))
            return ToolOutcome.error(f"No hay equipo {params.equipo!r}. Equipos: {codes}.")
        position = report.equipos.index(found) + 1
        body = _line(position, found) + f"\n(Lugar {position} de {len(report.equipos)}.)"
        shown = [found]
        summary = f"{found.equipo}: {_percent(found.probabilidad)} ({found.nivel})"
    else:
        shown = report.equipos[:RANKING_SIZE]
        lines = [_line(i, e) for i, e in enumerate(shown, start=1)]
        counts = {n: sum(e.nivel == n for e in report.equipos) for n in ("alto", "medio", "bajo")}
        lines.append(
            f"Resto de la planta: {len(report.equipos) - len(shown)} equipos más. Por nivel: "
            + ", ".join(f"{n} {c}" for n, c in counts.items())
            + "."
        )
        body = "\n".join(lines)
        summary = "ranking: " + ", ".join(f"{e.equipo} {e.nivel}" for e in shown[:3])
    return ToolOutcome(
        content=f"<riesgo>\n{_header(report)}\n{body}\n</riesgo>",
        summary=summary,
        events=[("riesgo", _event(report, shown))],
    )


TOOL = Tool(
    name="riesgo_de_falla",
    description=(
        "Estimación del modelo predictivo de qué equipos tienen más probabilidad de tener una "
        "falla (orden correctiva) en los próximos 14 días, con nivel (bajo/medio/alto) y "
        "factores. Sin `equipo` da el ranking de la planta; con `equipo`, el detalle. Es una "
        "estimación con datos simulados, solo para la planta de ejemplo; no crea órdenes."
    ),
    input_model=RiskInput,
    run=risk,
)
