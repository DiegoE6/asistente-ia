"""Riesgo de falla por equipo (fase 12): el modelo predictivo, en solo lectura."""

from typing import Annotated
from uuid import UUID

from fastapi import APIRouter, HTTPException, Query, status

from app.dependencies import SettingsDep, SourceRepoDep
from app.examples import EXAMPLE_PLANT
from app.predictive.predict import ONLY_EXAMPLE, RiskUnavailable
from app.predictive.service import assess_source, is_example

router = APIRouter(prefix="/v1", tags=["riesgo"])


@router.get("/riesgo")
def risk(
    settings: SettingsDep,
    sources: SourceRepoDep,
    fuente_id: Annotated[
        UUID | None, Query(description="Base de historial; si no se manda, la planta de ejemplo")
    ] = None,
    equipo: Annotated[
        str | None, Query(max_length=20, description="Código del equipo; vacío: ranking")
    ] = None,
) -> dict[str, object]:
    """Ranking de riesgo de falla en los próximos 14 días (o el detalle de un equipo), con
    nivel, factores, versión del modelo, fecha de corte y métricas de prueba.

    Es una estimación de un modelo entrenado con datos SIMULADOS de la planta de ejemplo; para
    cualquier otra base responde 422 con un mensaje claro.
    """
    source = sources.get(fuente_id) if fuente_id else sources.get_by_path(EXAMPLE_PLANT)
    if source is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "No existe esa fuente de datos.")
    if not is_example(source):
        raise HTTPException(status.HTTP_422_UNPROCESSABLE_CONTENT, ONLY_EXAMPLE)
    try:
        report = assess_source(source, settings.data_dir, settings.riesgo_tiempo_max_s)
    except RiskUnavailable as exc:
        raise HTTPException(status.HTTP_503_SERVICE_UNAVAILABLE, str(exc)) from exc
    body = report.as_dict()
    if equipo and equipo.strip():
        found = report.find(equipo)
        if found is None:
            raise HTTPException(status.HTTP_404_NOT_FOUND, f"No hay equipo {equipo!r}.")
        body["equipos"] = [e for e in body["equipos"] if e["equipo"] == found.equipo]
    return body
