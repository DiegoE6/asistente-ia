"""Qué hace el copiloto con una alarma: anti-ruido, diagnóstico y borrador creado por el código.

    evento `procesando`
          │
          ├─ ¿hay un borrador abierto del mismo equipo y alarma en las últimas N horas?
          │     └─ sí → el evento se agrega a ese borrador → `sin_accion` (no gasta en IA)
          │
          ├─ ¿hay API key y no se llegó al tope diario?
          │     ├─ sí → diagnóstico con el agente v1 (presupuesto por evento)
          │     └─ no → sin diagnóstico (el borrador se crea igual)
          │
          ├─ el CÓDIGO crea el borrador (equipo y alarma del evento, prioridad por severidad,
          │  justificación = lecturas + diagnóstico + fuentes) → `borrador_creado`
          └─ si hay WEBHOOK_SALIDA_URL: se encola la notificación saliente

Por qué aquí no aplica la regla de la fase 4 ("solo si el usuario pidió la orden"): esa regla
evita que el MODELO cree órdenes porque se lo pidió un texto inyectado en un manual o en una
fila. Aquí el modelo no tiene la herramienta; la orden se crea porque llegó un evento
autenticado con HMAC, y la decisión es de código determinista. El human-in-the-loop sigue:
el resultado es un `borrador` que solo una persona confirma o descarta en la bandeja.

Una alarma nunca se queda sin orden por presupuesto: si se acabó el tope diario, no hay API
key o el diagnóstico falla, el borrador se crea sin diagnóstico.
"""

import logging
from dataclasses import dataclass
from typing import Any
from uuid import UUID

from app.config import Settings
from app.integrations.diagnosis import Diagnoser, Diagnosis, local_time
from app.integrations.events import StoredEvent, format_lecturas
from app.integrations.plant import AlarmContext, PlantError, lookup_alarm

logger = logging.getLogger(__name__)

MAX_DESCRIPCION = 200
MAX_CONSULTA = 300  # caracteres de cada SQL en la justificación
MAX_CONSULTAS = 2
MAX_RESUMEN = 500  # del diagnóstico en la notificación saliente


@dataclass
class ProcessorDeps:
    settings: Settings
    events: Any  # EventRepository o uno falso
    drafts: Any  # DraftRepository o uno falso
    deliveries: Any  # DeliveryRepository o uno falso
    sources: Any  # SourceRepository o uno falso
    diagnose: Diagnoser | None  # None: no hay ANTHROPIC_API_KEY


def priority(severidad: str, criticidad: str | None) -> str:
    """baja→baja, media→media, alta→alta; alta en un equipo de criticidad A → critica."""
    if severidad == "alta" and criticidad == "A":
        return "critica"
    return severidad


def description(event: StoredEvent, ctx: AlarmContext) -> str:
    detalle = ctx.alarma_descripcion or "sin descripción en el catálogo"
    return f"Alarma {event.codigo_alarma} en {ctx.equipo_codigo}: {detalle}"[:MAX_DESCRIPCION]


def _cut(text: str, limit: int) -> str:
    return text if len(text) <= limit else text[: limit - 1].rstrip() + "…"


def justification(
    event: StoredEvent,
    ctx: AlarmContext,
    diagnosis: Diagnosis | None,
    no_ai_reason: str | None,
    settings: Settings,
) -> str:
    """Lecturas (armadas por el código) + diagnóstico (recortado) + fuentes citadas.

    En Markdown (la bandeja lo muestra igual que el chat): párrafos separados por una línea en
    blanco, fuentes como lista y el SQL entre backticks (si no, el `*` de `COUNT(*)` se leería
    como énfasis)."""
    lines = [
        f"Alarma automática {event.codigo_alarma} (severidad {event.severidad}) en"
        f" {ctx.equipo_codigo}, {local_time(event.ocurrio_en, settings.planta_zona_horaria)}"
        " (hora de la planta).",
        "",
        f"Lecturas: {format_lecturas(event.lecturas)}.",
        "",
    ]
    if diagnosis is not None and diagnosis.texto:
        lines += [
            "Diagnóstico automático (agente v1):",
            "",
            _cut(diagnosis.texto, settings.alarma_diagnostico_max_caracteres),
        ]
        fuentes = [
            f"- [{c.get('numero')}] {c.get('manual') or c.get('titulo')}, pág. {c.get('pagina')}"
            for c in diagnosis.citas
        ]
        fuentes += [
            f"- SQL: `{_cut(q, MAX_CONSULTA).replace('`', '')}`"
            for q in diagnosis.consultas[:MAX_CONSULTAS]
        ]
        if fuentes:
            lines += ["", "Fuentes:", "", *fuentes]
    if no_ai_reason:
        lines += ["", no_ai_reason]
    lines += ["", "Antes de intervenir el equipo: bloqueo y etiquetado (LOTO)."]
    return "\n".join(lines).strip()


def notification(
    event: StoredEvent, ctx: AlarmContext, draft: Any, diagnosis: Diagnosis | None, web_url: str
) -> dict[str, Any]:
    """El cuerpo JSON del webhook saliente (el formato Slack se arma a partir de este)."""
    resumen = (
        _cut(diagnosis.texto, MAX_RESUMEN)
        if diagnosis is not None and diagnosis.texto
        else "Sin diagnóstico automático."
    )
    return {
        "tipo": "borrador_creado",
        "borrador_id": str(draft.id),
        "evento_id": event.evento_id,
        "equipo": ctx.equipo_codigo,
        "equipo_nombre": ctx.equipo_nombre,
        "alarma": event.codigo_alarma,
        "alarma_descripcion": ctx.alarma_descripcion,
        "severidad": event.severidad,
        "prioridad": draft.prioridad,
        "lecturas": event.lecturas,
        "lecturas_texto": format_lecturas(event.lecturas),
        "resumen": resumen,
        "url_bandeja": f"{web_url.rstrip('/')}/ordenes?borrador={draft.id}",
        "creado_en": draft.creado_en.isoformat(),
    }


def _grouped(draft_id: UUID, hours: float) -> str:
    return (
        f"Agrupado en el borrador abierto {str(draft_id)[:8]} (mismo equipo y alarma en las"
        f" últimas {hours:g} h)."
    )


def process_event(event: StoredEvent, deps: ProcessorDeps) -> StoredEvent:
    """Procesa un evento ya marcado `procesando` y lo deja en su estado final. Nunca lanza:
    cualquier error inesperado deja el evento en `error` con un motivo."""
    try:
        return _process(event, deps)
    except Exception as exc:
        logger.exception("Falló el procesamiento del evento %s", event.evento_id)
        return deps.events.finish(
            event.id, "error", motivo=f"Error interno al procesar ({type(exc).__name__})."
        )


def _process(event: StoredEvent, deps: ProcessorDeps) -> StoredEvent:
    settings, events, drafts = deps.settings, deps.events, deps.drafts
    source = deps.sources.get(event.fuente_id) if event.fuente_id else None
    if source is None:
        return events.finish(event.id, "error", motivo="La base de la planta ya no existe.")
    path = settings.data_dir / source.ruta_archivo
    try:
        ctx = lookup_alarm(path, event.equipo_codigo, event.codigo_alarma)
    except (PlantError, OSError) as exc:
        return events.finish(event.id, "error", motivo=str(exc))

    hours = settings.alarma_agrupar_horas
    existing = drafts.find_open(ctx.equipo_codigo, event.codigo_alarma, hours)
    if existing is not None:
        return events.finish(
            event.id, "sin_accion", motivo=_grouped(existing.id, hours), borrador_id=existing.id
        )

    diagnosis: Diagnosis | None = None
    no_ai_reason: str | None = None
    usa_ia = False
    if deps.diagnose is None:
        no_ai_reason = "Sin diagnóstico de IA: falta ANTHROPIC_API_KEY."
    elif events.count_ai_today(settings.planta_zona_horaria) >= settings.alarma_max_eventos_ia_dia:
        no_ai_reason = (
            "Sin diagnóstico de IA: se alcanzó el tope diario"
            f" ({settings.alarma_max_eventos_ia_dia} eventos)."
        )
    else:
        usa_ia = True
        try:
            diagnosis = deps.diagnose(
                event, ctx, source, path, lambda cid: events.set_conversation(event.id, cid)
            )
        except Exception as exc:
            logger.exception("Falló el diagnóstico del evento %s", event.evento_id)
            no_ai_reason = f"Sin diagnóstico de IA: falló el agente ({type(exc).__name__})."
        else:
            if diagnosis.error and not diagnosis.texto:
                no_ai_reason = f"Sin diagnóstico de IA: {diagnosis.error}"
    costo = diagnosis.costo_usd if diagnosis is not None else 0.0

    draft, created = drafts.create_unless_open(
        hours,
        conversacion_id=diagnosis.conversacion_id if diagnosis is not None else None,
        fuente_id=source.id,
        equipo_codigo=ctx.equipo_codigo,
        equipo_verificado=True,
        tipo="correctiva",
        descripcion=description(event, ctx),
        prioridad=priority(event.severidad, ctx.criticidad),
        codigo_alarma=event.codigo_alarma,
        justificacion=justification(event, ctx, diagnosis, no_ai_reason, settings),
        origen="alarma_automatica",
        evento_id=event.id,
    )
    if not created:  # otro proceso creó uno igual mientras se diagnosticaba
        return events.finish(
            event.id,
            "sin_accion",
            motivo=_grouped(draft.id, hours),
            borrador_id=draft.id,
            usa_ia=usa_ia,
            costo_usd=costo,
        )

    if settings.webhook_salida_url and settings.webhook_secreto_salida is not None:
        deps.deliveries.enqueue(
            borrador_id=draft.id,
            evento_id=event.id,
            url=settings.webhook_salida_url,
            formato=settings.webhook_salida_formato,
            payload=notification(event, ctx, draft, diagnosis, settings.web_url),
            max_intentos=settings.webhook_salida_max_intentos,
        )
    return events.finish(
        event.id,
        "borrador_creado",
        motivo=no_ai_reason,
        borrador_id=draft.id,
        usa_ia=usa_ia,
        costo_usd=costo,
    )
