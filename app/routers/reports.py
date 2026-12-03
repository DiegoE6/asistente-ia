"""Endpoint para convertir un reporte de falla escrito a mano en datos estructurados."""

from fastapi import APIRouter

from app.dependencies import SettingsDep
from app.llm.client import LLMClientDep
from app.llm.reports import ReportRequest, StructuredReport, structure_report

router = APIRouter(prefix="/v1/reportes", tags=["reportes"])


@router.post("/estructurar", response_model=StructuredReport)
def structure(
    request: ReportRequest, settings: SettingsDep, client: LLMClientDep
) -> StructuredReport:
    """Convierte un reporte en texto libre en datos validados.

    Lo que el texto no menciona va en `null`. Si Claude propone un código de equipo o de
    alarma que no aparece en el texto, se descarta (queda en `null`) y se explica en
    `advertencias`.
    """
    return structure_report(client, settings, request)
