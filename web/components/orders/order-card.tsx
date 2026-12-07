"use client";

import { AlertTriangle, Siren } from "lucide-react";
import type { ReactNode } from "react";

import { AnswerMarkdown } from "@/components/chat/answer-markdown";
import { DuotonePhoto } from "@/components/ui/photo";
import { formatDateTime, formatReadings } from "@/lib/format";
import { ORDER_STATE_LABELS, ORDER_TYPE_LABELS, photoForType, PRIORITY_LABELS, SEVERITY_LABELS } from "@/lib/labels";
import type { AlarmInfo, OrderOrigin, OrderState, OrderType, Priority } from "@/lib/types";
import { useEquipment } from "@/lib/use-equipment";

export interface OrderLike {
  equipo_codigo: string;
  equipo_verificado: boolean;
  tipo: OrderType;
  prioridad: Priority;
  descripcion: string;
  justificacion: string;
  codigo_alarma: string | null;
  fuente_id: string | null;
  estado?: OrderState;
  creado_en?: string;
  resuelto_por?: string | null;
  resuelto_en?: string | null;
  comentario?: string | null;
  advertencias?: string[];
  origen?: OrderOrigin;
  alarma?: AlarmInfo | null;
}

/** Fase 10: la orden la creó el sistema por una alarma del SCADA (no una persona en el chat). */
export function AutoAlarmBadge() {
  return (
    <span className="inline-flex items-center gap-1 rounded border border-amber/60 bg-amber/10 px-1.5 py-px text-xs font-medium text-amber">
      <Siren aria-hidden className="size-3.5" />
      Alarma automática
    </span>
  );
}

function AlarmDetails({ alarma }: { alarma: AlarmInfo }) {
  const readings = formatReadings(alarma.lecturas);
  return (
    <>
      <dt className="text-text-2">Evento</dt>
      <dd className="flex flex-wrap items-center gap-x-2 gap-y-1">
        <span>Severidad {SEVERITY_LABELS[alarma.severidad].toLowerCase()}</span>
        <span className="font-mono text-xs text-muted">{formatDateTime(alarma.ocurrio_en)}</span>
        {alarma.eventos > 1 && (
          <span className="text-xs text-text-2" title="Alarmas iguales que se agruparon en esta orden (anti-ruido)">
            · {alarma.eventos} eventos agrupados
          </span>
        )}
      </dd>
      {readings.length > 0 && (
        <>
          <dt className="text-text-2">Lecturas</dt>
          <dd className="flex flex-wrap gap-1.5">
            {readings.map(([label, value]) => (
              <span key={label} className="plate">
                {label} <span className="font-mono text-text">{value}</span>
              </span>
            ))}
          </dd>
        </>
      )}
    </>
  );
}

const PRIORITY_TONE: Record<Priority, string> = {
  baja: "text-text-2 border-line",
  media: "text-text border-line",
  alta: "text-warn border-warn/50",
  critica: "text-fail border-fail/60",
};

const NO_CITATIONS: never[] = [];
const noop = () => {};

const STATE_LED: Record<OrderState, string | undefined> = { borrador: "running", confirmada: "ok", descartada: undefined };

/** Tarjeta de una orden. La barra lateral dice de dónde viene: ámbar = espera aprobación (v2),
 *  cian = borrador (v1) o resuelta. `children` lleva las acciones. */
export function OrderCard({
  order,
  accent,
  title,
  children,
  className = "",
  id,
}: {
  order: OrderLike;
  accent: "amber" | "cyan";
  title: string;
  children?: ReactNode;
  className?: string;
  id?: string;
}) {
  const equipment = useEquipment(order.fuente_id, [order.equipo_codigo]);
  const place = equipment ? [equipment.linea, equipment.area].filter((v, i, all) => v && all.indexOf(v) === i) : [];
  const warnings = order.advertencias ?? [];

  return (
    <article id={id} className={`panel relative overflow-hidden ${className}`} aria-label={`${title}: ${order.equipo_codigo}`}>
      <span aria-hidden className={`absolute inset-y-0 left-0 w-1 ${accent === "amber" ? "bg-amber" : "bg-cyan"}`} />
      <div className="flex gap-3 p-4 pl-5">
        <DuotonePhoto
          photo={photoForType(equipment?.tipo)}
          sizes="96px"
          className="hidden h-16 w-24 shrink-0 rounded sm:block"
          decorative
        />
        <div className="min-w-0 flex-1 space-y-2">
          <div className="flex flex-wrap items-center gap-x-3 gap-y-1">
            <p className="text-xs font-medium text-text-2">{title}</p>
            {order.origen === "alarma_automatica" && <AutoAlarmBadge />}
            {order.estado && (
              <span className="inline-flex items-center gap-1.5 text-xs text-text-2">
                <span className="led" data-state={STATE_LED[order.estado]} aria-hidden />
                {ORDER_STATE_LABELS[order.estado]}
              </span>
            )}
          </div>
          <div className="flex flex-wrap items-center gap-x-3 gap-y-1">
            <h3 className="font-mono text-xl font-medium text-text">{order.equipo_codigo}</h3>
            <span className="inline-flex items-center gap-1.5 text-xs text-text-2" title={order.equipo_verificado ? "El código existe en la base" : "El código no se encontró en la base"}>
              <span className="led" data-state={order.equipo_verificado ? "ok" : "warn"} aria-hidden />
              {order.equipo_verificado ? "Equipo verificado" : "Equipo sin verificar"}
            </span>
            {place.map((p) => (
              <span key={p} className="plate">
                {p}
              </span>
            ))}
          </div>
          <dl className="grid grid-cols-[auto_1fr] gap-x-4 gap-y-1 text-sm">
            <dt className="text-text-2">Tipo</dt>
            <dd>{ORDER_TYPE_LABELS[order.tipo]}</dd>
            <dt className="text-text-2">Prioridad</dt>
            <dd>
              <span className={`rounded border px-1.5 text-xs font-medium ${PRIORITY_TONE[order.prioridad]}`}>{PRIORITY_LABELS[order.prioridad]}</span>
            </dd>
            {order.codigo_alarma && (
              <>
                <dt className="text-text-2">Alarma</dt>
                <dd className="font-mono text-cyan">{order.codigo_alarma}</dd>
              </>
            )}
            {order.alarma && <AlarmDetails alarma={order.alarma} />}
            <dt className="text-text-2">Trabajo</dt>
            <dd>{order.descripcion}</dd>
            <dt className="text-text-2">{order.origen === "alarma_automatica" ? "Diagnóstico" : "Por qué"}</dt>
            <dd className="text-text-2">
              {order.origen === "alarma_automatica" ? (
                // El diagnóstico viene en Markdown (como en el chat); react-markdown no interpreta HTML.
                <AnswerMarkdown text={order.justificacion} citations={NO_CITATIONS} onCite={noop} />
              ) : (
                order.justificacion
              )}
            </dd>
            {order.resuelto_por && (
              <>
                <dt className="text-text-2">Resolvió</dt>
                <dd>
                  {order.resuelto_por}
                  {order.resuelto_en && <span className="font-mono text-xs text-muted"> {formatDateTime(order.resuelto_en)}</span>}
                </dd>
              </>
            )}
            {order.comentario && (
              <>
                <dt className="text-text-2">Comentario</dt>
                <dd>{order.comentario}</dd>
              </>
            )}
          </dl>
          {warnings.length > 0 && (
            <ul className="space-y-1">
              {warnings.map((w) => (
                <li key={w} className="flex gap-2 text-sm text-warn">
                  <AlertTriangle aria-hidden className="mt-0.5 size-4 shrink-0" />
                  {w}
                </li>
              ))}
            </ul>
          )}
          {children}
        </div>
      </div>
    </article>
  );
}
