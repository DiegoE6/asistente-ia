"use client";

import { ClipboardList, MessageSquare, RotateCw, Send, Siren } from "lucide-react";
import Link from "next/link";
import { useEffect, useState } from "react";

import { Empty, ErrorNotice, Loading, PageHeader } from "@/components/ui/states";
import { errorMessage, postJson } from "@/lib/api";
import { formatDateTime, formatReadings, formatUntil, formatUsd } from "@/lib/format";
import { DELIVERY_STATE_LABELS, EVENT_STATE_LABELS, SEVERITY_LABELS } from "@/lib/labels";
import type { AlarmEvent, Delivery, DeliveryState, EventState, Severity } from "@/lib/types";
import { useApi } from "@/lib/use-api";

const REFRESH_MS = 10_000;

const EVENT_LED: Record<EventState, string | undefined> = {
  recibido: "paused",
  procesando: "running",
  borrador_creado: "ok",
  sin_accion: undefined,
  error: "fail",
};

const DELIVERY_LED: Record<DeliveryState, string> = { pendiente: "running", entregada: "ok", fallida: "fail" };

const SEVERITY_TONE: Record<Severity, string> = {
  baja: "text-text-2 border-line",
  media: "text-text border-line",
  alta: "text-warn border-warn/50",
};

const EVENT_FILTERS: (EventState | "todos")[] = ["todos", "borrador_creado", "sin_accion", "error"];

function State({ led, label }: { led: string | undefined; label: string }) {
  return (
    <span className="inline-flex items-center gap-1.5 whitespace-nowrap">
      <span className="led" data-state={led} aria-hidden />
      {label}
    </span>
  );
}

function OrderLink({ id }: { id: string }) {
  return (
    <Link href={`/ordenes?borrador=${id}`} className="inline-flex items-center gap-1 text-cyan underline-offset-2 hover:underline">
      <ClipboardList aria-hidden className="size-3.5" />
      <span className="font-mono">{id.slice(0, 8)}</span>
    </Link>
  );
}

function EventsTable({ events }: { events: AlarmEvent[] }) {
  return (
    <div className="panel overflow-x-auto">
      <table className="w-full min-w-[56rem] text-sm">
        <caption className="sr-only">Eventos de alarma recibidos</caption>
        <thead className="text-left text-xs text-text-2">
          <tr className="border-b border-line">
            <th scope="col" className="px-3 py-2 font-medium">Recibido</th>
            <th scope="col" className="px-3 py-2 font-medium">Equipo · alarma</th>
            <th scope="col" className="px-3 py-2 font-medium">Severidad</th>
            <th scope="col" className="px-3 py-2 font-medium">Lecturas</th>
            <th scope="col" className="px-3 py-2 font-medium">Estado</th>
            <th scope="col" className="px-3 py-2 text-right font-medium">Costo IA</th>
            <th scope="col" className="px-3 py-2 font-medium">Resultado</th>
          </tr>
        </thead>
        <tbody>
          {events.map((event) => (
            <tr key={event.id} className="border-b border-line/60 align-top last:border-0">
              <td className="px-3 py-2">
                <span className="block whitespace-nowrap">{formatDateTime(event.recibido_en)}</span>
                <span className="block font-mono text-xs text-muted" title="evento_id del emisor">
                  {event.evento_id}
                </span>
              </td>
              <td className="whitespace-nowrap px-3 py-2 font-mono">
                {event.equipo_codigo} <span className="text-cyan">{event.codigo_alarma}</span>
              </td>
              <td className="px-3 py-2">
                <span className={`rounded border px-1.5 text-xs font-medium ${SEVERITY_TONE[event.severidad]}`}>{SEVERITY_LABELS[event.severidad]}</span>
              </td>
              <td className="px-3 py-2">
                {formatReadings(event.lecturas).map(([label, value]) => (
                  <span key={label} className="block whitespace-nowrap text-text-2">
                    {label} <span className="font-mono text-text">{value}</span>
                  </span>
                ))}
              </td>
              <td className="px-3 py-2">
                <State led={EVENT_LED[event.estado]} label={EVENT_STATE_LABELS[event.estado]} />
              </td>
              <td className="px-3 py-2 text-right font-mono tabular-nums text-text-2">
                {event.usa_ia ? formatUsd(Number(event.costo_usd)) : "—"}
              </td>
              <td className="max-w-xs px-3 py-2">
                <div className="flex flex-wrap gap-x-3 gap-y-1">
                  {event.borrador_id && <OrderLink id={event.borrador_id} />}
                  {event.conversacion_id && (
                    <Link href={`/?c=${event.conversacion_id}`} className="inline-flex items-center gap-1 text-cyan underline-offset-2 hover:underline">
                      <MessageSquare aria-hidden className="size-3.5" />
                      Diagnóstico
                    </Link>
                  )}
                </div>
                {event.motivo && <p className="mt-1 text-xs text-text-2">{event.motivo}</p>}
              </td>
            </tr>
          ))}
        </tbody>
      </table>
    </div>
  );
}

function RetryButton({ delivery, onDone }: { delivery: Delivery; onDone: () => void }) {
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);

  async function retry() {
    setBusy(true);
    setError(null);
    try {
      await postJson<Delivery>(`/v1/entregas/${delivery.id}/reintentar`, {});
      onDone();
    } catch (err) {
      setError(errorMessage(err));
    } finally {
      setBusy(false);
    }
  }

  return (
    <div>
      <button type="button" onClick={retry} disabled={busy} className="btn btn-outline min-h-8 px-2.5 text-xs">
        <RotateCw aria-hidden className={`size-3.5 ${busy ? "animate-spin" : ""}`} />
        Reintentar
      </button>
      {error && (
        <p role="alert" className="mt-1 text-xs text-fail">
          {error}
        </p>
      )}
    </div>
  );
}

function DeliveriesTable({ deliveries, onRetried }: { deliveries: Delivery[]; onRetried: () => void }) {
  return (
    <div className="panel overflow-x-auto">
      <table className="w-full min-w-[52rem] text-sm">
        <caption className="sr-only">Entregas del webhook saliente</caption>
        <thead className="text-left text-xs text-text-2">
          <tr className="border-b border-line">
            <th scope="col" className="px-3 py-2 font-medium">Creada</th>
            <th scope="col" className="px-3 py-2 font-medium">Orden</th>
            <th scope="col" className="px-3 py-2 font-medium">Estado</th>
            <th scope="col" className="px-3 py-2 text-right font-medium">Intento</th>
            <th scope="col" className="px-3 py-2 font-medium">Último resultado</th>
            <th scope="col" className="px-3 py-2 font-medium">
              <span className="sr-only">Acción</span>
            </th>
          </tr>
        </thead>
        <tbody>
          {deliveries.map((delivery) => (
            <tr key={delivery.id} className="border-b border-line/60 align-top last:border-0">
              <td className="px-3 py-2">
                <span className="block whitespace-nowrap">{formatDateTime(delivery.creado_en)}</span>
                <span className="block max-w-[16rem] truncate font-mono text-xs text-muted" title={delivery.url}>
                  {delivery.formato} → {delivery.url}
                </span>
              </td>
              <td className="px-3 py-2">{delivery.borrador_id ? <OrderLink id={delivery.borrador_id} /> : "—"}</td>
              <td className="px-3 py-2">
                <State led={DELIVERY_LED[delivery.estado]} label={DELIVERY_STATE_LABELS[delivery.estado]} />
                {delivery.estado === "pendiente" && delivery.intentos > 0 && (
                  <span className="block text-xs text-text-2">Reintento {formatUntil(delivery.proximo_intento_en)}</span>
                )}
                {delivery.estado === "entregada" && delivery.entregado_en && (
                  <span className="block font-mono text-xs text-muted">{formatDateTime(delivery.entregado_en)}</span>
                )}
              </td>
              <td className="px-3 py-2 text-right font-mono tabular-nums">
                {delivery.intentos}/{delivery.max_intentos}
              </td>
              <td className="max-w-xs px-3 py-2">
                {delivery.ultimo_codigo !== null && <span className="font-mono">HTTP {delivery.ultimo_codigo}</span>}
                {delivery.ultimo_error && delivery.ultimo_error !== `HTTP ${delivery.ultimo_codigo}` && (
                  <span className="block break-words text-xs text-fail">{delivery.ultimo_error}</span>
                )}
                {delivery.ultimo_codigo === null && !delivery.ultimo_error && <span className="text-text-2">Sin intentos</span>}
              </td>
              <td className="px-3 py-2 text-right">{delivery.estado === "fallida" && <RetryButton delivery={delivery} onDone={onRetried} />}</td>
            </tr>
          ))}
        </tbody>
      </table>
    </div>
  );
}

export function EventsPage() {
  const [filter, setFilter] = useState<EventState | "todos">("todos");
  const events = useApi<AlarmEvent[]>(`/v1/eventos?limite=100${filter === "todos" ? "" : `&estado=${filter}`}`);
  const deliveries = useApi<Delivery[]>("/v1/entregas?limite=100");
  const { reload: reloadEvents } = events;
  const { reload: reloadDeliveries } = deliveries;

  // Se refresca solo: el diagnóstico y los reintentos pasan en segundo plano en la API.
  useEffect(() => {
    const timer = window.setInterval(() => {
      if (document.visibilityState !== "visible") return;
      reloadEvents();
      reloadDeliveries();
    }, REFRESH_MS);
    return () => window.clearInterval(timer);
  }, [reloadEvents, reloadDeliveries]);

  const failed = deliveries.data?.filter((d) => d.estado === "fallida").length ?? 0;

  return (
    <div className="mx-auto w-full max-w-6xl px-3 py-6 sm:px-5">
      <PageHeader
        title="Eventos"
        description="Alarmas que manda el sistema de la planta por webhook y avisos que el copiloto manda a otros sistemas. Se actualiza cada 10 s."
      />

      <section aria-labelledby="eventos" className="mb-8">
        <div className="mb-3 flex flex-wrap items-center justify-between gap-3">
          <h2 id="eventos" className="flex items-center gap-2 text-lg font-semibold">
            <Siren aria-hidden className="size-4 text-amber" />
            Alarmas recibidas
          </h2>
          <div role="group" aria-label="Estado del evento" className="flex rounded-md border border-line bg-inset p-0.5">
            {EVENT_FILTERS.map((f) => (
              <button
                key={f}
                type="button"
                aria-pressed={filter === f}
                onClick={() => setFilter(f)}
                className={`rounded px-2.5 py-1 text-sm transition-colors ${filter === f ? "bg-raised text-text shadow-sm" : "text-text-2 hover:text-text"}`}
              >
                {f === "todos" ? "Todos" : EVENT_STATE_LABELS[f]}
              </button>
            ))}
          </div>
        </div>
        {events.loading && !events.data && <Loading rows={2} />}
        {events.error && <ErrorNotice message={events.error} onRetry={events.reload} />}
        {events.data && events.data.length === 0 && (
          <Empty title={filter === "todos" ? "Todavía no llegan alarmas" : "Ningún evento con ese estado"} icon={<Siren className="size-6" aria-hidden />}>
            {filter === "todos" ? (
              <>
                Simula una con <code className="font-mono text-text">uv run python -m scripts.simular_alarma</code>.
              </>
            ) : (
              "Cambia el filtro para ver los demás."
            )}
          </Empty>
        )}
        {events.data && events.data.length > 0 && <EventsTable events={events.data} />}
      </section>

      <section aria-labelledby="entregas">
        <h2 id="entregas" className="mb-3 flex items-center gap-2 text-lg font-semibold">
          <Send aria-hidden className="size-4 text-cyan" />
          Notificaciones salientes
          {failed > 0 && <span className="font-mono text-sm text-fail">{failed} fallidas</span>}
        </h2>
        {deliveries.loading && !deliveries.data && <Loading rows={1} />}
        {deliveries.error && <ErrorNotice message={deliveries.error} onRetry={deliveries.reload} />}
        {deliveries.data && deliveries.data.length === 0 && (
          <Empty title="Sin notificaciones" icon={<Send className="size-6" aria-hidden />}>
            Se mandan cuando una alarma crea un borrador y está configurado WEBHOOK_SALIDA_URL.
          </Empty>
        )}
        {deliveries.data && deliveries.data.length > 0 && <DeliveriesTable deliveries={deliveries.data} onRetried={deliveries.reload} />}
      </section>
    </div>
  );
}
