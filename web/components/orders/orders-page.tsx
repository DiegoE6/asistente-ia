"use client";

import { ClipboardList, MessageSquare } from "lucide-react";
import Link from "next/link";
import { useEffect, useMemo, useState } from "react";

import { Empty, ErrorNotice, Loading, PageHeader } from "@/components/ui/states";
import { postStream, resumePath } from "@/lib/agent-stream";
import { ApiError, postJson } from "@/lib/api";
import { formatDateTime } from "@/lib/format";
import { agentErrorText, ORDER_STATE_LABELS, ORDER_TYPE_LABELS, PRIORITY_LABELS } from "@/lib/labels";
import type { DraftOrder, OrderState, OrderType, PendingApproval, Priority } from "@/lib/types";
import { useApi } from "@/lib/use-api";

import { OrderCard } from "./order-card";
import { ResolveForm, type Decision } from "./resolve-form";

const STATES: (OrderState | "todas")[] = ["todas", "borrador", "confirmada", "descartada"];

/** Aprobar desde la bandeja reanuda el grafo igual que en el chat; aquí solo importa que termine. */
async function resumeFromTray(conversationId: string, decision: Decision) {
  const events = await postStream(resumePath(conversationId), decision);
  for await (const event of events) {
    if (event.event === "error") throw new ApiError(503, agentErrorText(event.data.codigo, event.data.mensaje));
  }
}

function orderSource(order: DraftOrder): string {
  if (order.origen === "alarma_automatica") return "Creada por el sistema";
  return order.conversacion_id ? "Del agente" : "Orden";
}

export function OrdersPage() {
  const [state, setState] = useState<OrderState | "todas">("todas");
  const [code, setCode] = useState("");
  const [type, setType] = useState<OrderType | "">("");
  const [priority, setPriority] = useState<Priority | "">("");
  const pending = useApi<PendingApproval[]>("/v2/agente/pendientes");
  const orders = useApi<DraftOrder[]>(`/v1/ordenes-borrador?limite=200${state === "todas" ? "" : `&estado=${state}`}`);

  const filtered = useMemo(() => {
    const query = code.trim().toUpperCase();
    return (orders.data ?? []).filter(
      (o) =>
        (!query || o.equipo_codigo.toUpperCase().includes(query)) &&
        (!type || o.tipo === type) &&
        (!priority || o.prioridad === priority),
    );
  }, [orders.data, code, type, priority]);

  function reloadAll() {
    pending.reload();
    orders.reload();
  }

  async function resolveDraft(order: DraftOrder, decision: Decision) {
    await postJson<DraftOrder>(`/v1/ordenes-borrador/${order.id}/${decision.aprobado ? "confirmar" : "descartar"}`, {
      resuelto_por: decision.resuelto_por,
    });
    orders.reload();
  }

  async function resolvePending(item: PendingApproval, decision: Decision) {
    await resumeFromTray(item.conversacion_id, decision);
    reloadAll();
  }

  const pendingCount = pending.data?.length ?? 0;

  // La notificación del webhook saliente liga a /ordenes?borrador=<id>: se resalta esa orden.
  const [highlight, setHighlight] = useState<string | null>(null);
  useEffect(() => {
    const id = new URLSearchParams(window.location.search).get("borrador");
    if (id) Promise.resolve().then(() => setHighlight(id));
  }, []);
  useEffect(() => {
    if (highlight && orders.data) document.getElementById(`orden-${highlight}`)?.scrollIntoView({ block: "center" });
  }, [highlight, orders.data]);

  return (
    <div className="mx-auto w-full max-w-5xl px-3 py-6 sm:px-5">
      <PageHeader title="Órdenes de trabajo" description="Las órdenes que propone el agente o el sistema (por una alarma) no cuentan hasta que una persona las confirma." />

      <section aria-labelledby="pendientes" className="mb-8">
        <h2 id="pendientes" className="mb-3 flex items-center gap-2 text-lg font-semibold">
          <span className="led" data-state={pendingCount ? "running" : undefined} aria-hidden />
          Esperando aprobación
          {pendingCount > 0 && <span className="font-mono text-sm text-amber">{pendingCount}</span>}
        </h2>
        {pending.loading && !pending.data && <Loading rows={1} />}
        {pending.error && <ErrorNotice message={pending.error} onRetry={pending.reload} />}
        {pending.data && pendingCount === 0 && (
          <p className="text-sm text-text-2">Nada pendiente. Las órdenes que proponga el agente v2 aparecerán aquí y en su conversación.</p>
        )}
        <div className="space-y-3">
          {pending.data?.map((item) => (
            <OrderCard key={item.conversacion_id} order={item.propuesta} accent="amber" title="Propuesta del agente v2">
              <p className="text-sm text-text-2">
                Pregunta: <span className="text-text">{item.pregunta}</span>
                <span className="font-mono text-xs text-muted"> {formatDateTime(item.creado_en)}</span>
              </p>
              <Link href={`/?c=${item.conversacion_id}`} className="inline-flex items-center gap-1.5 text-sm text-cyan underline-offset-2 hover:underline">
                <MessageSquare aria-hidden className="size-3.5" />
                Ver la conversación
              </Link>
              <ResolveForm onResolve={(decision) => resolvePending(item, decision)} />
            </OrderCard>
          ))}
        </div>
      </section>

      <section aria-labelledby="todas">
        <h2 id="todas" className="mb-3 text-lg font-semibold">
          Todas las órdenes
        </h2>
        <div className="mb-4 flex flex-wrap items-end gap-3">
          <div role="group" aria-label="Estado" className="flex rounded-md border border-line bg-inset p-0.5">
            {STATES.map((s) => (
              <button
                key={s}
                type="button"
                aria-pressed={state === s}
                onClick={() => setState(s)}
                className={`rounded px-2.5 py-1 text-sm transition-colors ${state === s ? "bg-raised text-text shadow-sm" : "text-text-2 hover:text-text"}`}
              >
                {s === "todas" ? "Todas" : ORDER_STATE_LABELS[s]}
              </button>
            ))}
          </div>
          <div>
            <label htmlFor="f-equipo" className="label">
              Equipo
            </label>
            <input id="f-equipo" className="field h-9 w-32 font-mono uppercase" placeholder="EX-03" value={code} onChange={(e) => setCode(e.target.value)} />
          </div>
          <div>
            <label htmlFor="f-tipo" className="label">
              Tipo
            </label>
            <select id="f-tipo" className="field h-9" value={type} onChange={(e) => setType(e.target.value as OrderType | "")}>
              <option value="">Todos</option>
              {Object.entries(ORDER_TYPE_LABELS).map(([value, label]) => (
                <option key={value} value={value}>
                  {label}
                </option>
              ))}
            </select>
          </div>
          <div>
            <label htmlFor="f-prioridad" className="label">
              Prioridad
            </label>
            <select id="f-prioridad" className="field h-9" value={priority} onChange={(e) => setPriority(e.target.value as Priority | "")}>
              <option value="">Todas</option>
              {Object.entries(PRIORITY_LABELS).map(([value, label]) => (
                <option key={value} value={value}>
                  {label}
                </option>
              ))}
            </select>
          </div>
        </div>

        {orders.loading && !orders.data && <Loading />}
        {orders.error && <ErrorNotice message={orders.error} onRetry={orders.reload} />}
        {orders.data && filtered.length === 0 && (
          <Empty title={orders.data.length ? "Ninguna orden coincide con los filtros" : "Todavía no hay órdenes"} icon={<ClipboardList className="size-6" aria-hidden />}>
            {orders.data.length ? "Quita algún filtro para ver más." : "Pídele al agente que abra una orden para un equipo."}
          </Empty>
        )}
        <p className="sr-only" aria-live="polite">
          {orders.data ? `${filtered.length} órdenes` : ""}
        </p>
        <div className="space-y-3">
          {filtered.map((order) => (
            <OrderCard
              key={order.id}
              order={order}
              accent={order.estado === "borrador" ? "amber" : "cyan"}
              title={`${orderSource(order)} del ${formatDateTime(order.creado_en)}`}
              className={highlight === order.id ? "ring-2 ring-amber" : ""}
              id={`orden-${order.id}`}
            >
              {order.origen === "alarma_automatica" && order.conversacion_id && (
                <Link href={`/?c=${order.conversacion_id}`} className="inline-flex items-center gap-1.5 text-sm text-cyan underline-offset-2 hover:underline">
                  <MessageSquare aria-hidden className="size-3.5" />
                  Ver el diagnóstico completo
                </Link>
              )}
              {order.estado === "borrador" && (
                <ResolveForm
                  withComment={false}
                  approveLabel="Confirmar"
                  rejectLabel="Descartar"
                  onResolve={(decision) => resolveDraft(order, decision)}
                />
              )}
            </OrderCard>
          ))}
        </div>
      </section>
    </div>
  );
}
