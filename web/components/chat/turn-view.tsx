"use client";

import { AlertTriangle, Info } from "lucide-react";
import { useState } from "react";

import { OrderCard } from "@/components/orders/order-card";
import { ResolveForm, type Decision } from "@/components/orders/resolve-form";
import type { Turn } from "@/lib/chat-reducer";
import { formatInt, formatTime, formatTokens, formatUsd } from "@/lib/format";
import { agentErrorText, nodeLabel } from "@/lib/labels";
import type { Citation, NodeUsage } from "@/lib/types";

import { AnswerMarkdown } from "./answer-markdown";
import { EquipmentChip } from "./equipment-chip";
import { FeedbackButtons } from "./feedback-buttons";
import { RiskBlock } from "./risk-block";
import { SqlBlock } from "./sql-block";
import { TraceConsole } from "./trace-console";

function UsageFooter({ turn }: { turn: Turn }) {
  const [open, setOpen] = useState(false);
  const usage = turn.usage;
  if (!usage) return null;
  const nodes = (usage.byNode ?? []).filter((n) => n.costo_usd > 0 || n.tokens_entrada > 0);
  return (
    <div className="font-mono text-xs text-muted">
      <p className="flex flex-wrap items-center gap-x-3 gap-y-1">
        <span className="text-text-2">{formatUsd(usage.total.costo_usd)}</span>
        <span>{formatTokens(usage.total.tokens_entrada, usage.total.tokens_salida)}</span>
        {usage.iterations > 0 && <span>{formatInt(usage.iterations)} llamadas a Claude</span>}
        {usage.models && usage.models.length > 1 && <span>Modelos: {usage.models.map((m) => m.replace("claude-", "")).join(" + ")}</span>}
        {usage.trimmedTurns ? <span>{usage.trimmedTurns} turnos viejos fuera del contexto</span> : null}
        {nodes.length > 0 && (
          <button type="button" onClick={() => setOpen(!open)} aria-expanded={open} className="underline underline-offset-2 hover:text-text">
            {open ? "Ocultar costo por nodo" : "Costo por nodo"}
          </button>
        )}
      </p>
      {open && <NodeUsageTable nodes={nodes} />}
    </div>
  );
}

function NodeUsageTable({ nodes }: { nodes: NodeUsage[] }) {
  return (
    <table className="mt-2 border-collapse text-xs">
      <thead>
        <tr className="text-left text-text-2">
          <th scope="col" className="pr-4 font-medium">Nodo</th>
          <th scope="col" className="pr-4 text-right font-medium">Entrada</th>
          <th scope="col" className="pr-4 text-right font-medium">Salida</th>
          <th scope="col" className="text-right font-medium">Costo</th>
        </tr>
      </thead>
      <tbody>
        {nodes.map((n, i) => (
          <tr key={`${n.nodo}-${i}`}>
            <td className="pr-4 font-sans text-text-2">{nodeLabel(n.nodo)}</td>
            <td className="pr-4 text-right tabular-nums">{formatInt(n.tokens_entrada)}</td>
            <td className="pr-4 text-right tabular-nums">{formatInt(n.tokens_salida)}</td>
            <td className="text-right tabular-nums">{formatUsd(n.costo_usd)}</td>
          </tr>
        ))}
      </tbody>
    </table>
  );
}

function ReviewNotice({ turn }: { turn: Turn }) {
  const review = turn.review;
  if (!review || review.advertencias.length === 0) return null;
  return (
    <div className="flex max-w-[68ch] gap-2 rounded-md border border-warn/40 bg-warn/5 px-3 py-2 text-sm">
      <AlertTriangle aria-hidden className="mt-0.5 size-4 shrink-0 text-warn" />
      <div>
        <p className="font-medium text-text">Revisión automática</p>
        {review.advertencias.map((w) => (
          <p key={w} className="text-text-2">
            {w}
          </p>
        ))}
      </div>
    </div>
  );
}

export function TurnView({
  turn,
  sourceId,
  conversationId,
  onCite,
  onResolve,
  isLast,
}: {
  turn: Turn;
  sourceId: string | null;
  conversationId: string | null;
  onCite: (citation: Citation) => void;
  onResolve: (turnId: string, decision: Decision) => Promise<void>;
  isLast: boolean;
}) {
  const streaming = turn.status === "streaming";
  const showCaret = streaming && isLast && turn.text.length > 0;
  const resolvedIds = new Set(turn.drafts.map((d) => d.id));
  const proposalPending = turn.proposal && !resolvedIds.has(turn.proposal.id);

  return (
    <article className="relative pl-4" aria-label={`Pregunta: ${turn.question}`}>
      {/* Riel vertical de la bitácora: ámbar mientras el turno corre. */}
      <span aria-hidden className={`absolute inset-y-0 left-0 w-px ${streaming ? "bg-amber" : "bg-line"}`} />
      <header className="mb-3 flex items-baseline gap-3">
        <h2 className="min-w-0 flex-1 text-base font-semibold leading-6 break-words">{turn.question}</h2>
        {turn.askedAt && <time className="shrink-0 font-mono text-xs text-muted" dateTime={turn.askedAt}>{formatTime(turn.askedAt)}</time>}
      </header>

      <div className="space-y-3">
        {turn.equipmentCodes.length > 0 && <EquipmentChip sourceId={sourceId} codes={turn.equipmentCodes} />}

        <TraceConsole turn={turn} />

        {turn.sqls.map((run) => (
          <SqlBlock key={run.id} run={run} />
        ))}

        {turn.risks.map((estimate, i) => (
          <RiskBlock key={`riesgo-${i}`} estimate={estimate} />
        ))}

        {(turn.text || streaming) && (
          <div aria-busy={streaming} className={showCaret ? "with-caret" : ""}>
            {turn.text ? (
              <AnswerMarkdown text={turn.text} citations={turn.citations} onCite={onCite} />
            ) : (
              <p className="text-sm text-muted">Esperando respuesta…</p>
            )}
          </div>
        )}

        {turn.citations.length > 0 && !streaming && (
          <p className="text-xs text-muted">
            {turn.citations.length === 1 ? "1 cita" : `${turn.citations.length} citas`} del manual: toca el número para ver la página.
          </p>
        )}

        {turn.manualFilters.length > 0 && !streaming && (
          <p className="text-xs text-muted">
            Búsqueda en manuales: {turn.manualFilters.join("; ")}.
          </p>
        )}

        {turn.drafts.map((draft) => (
          <OrderCard
            key={draft.id}
            order={draft}
            accent="cyan"
            title={draft.estado === "borrador" ? "Orden en borrador: confírmala en la bandeja de órdenes" : "Orden registrada"}
            className="card-enter"
          />
        ))}

        {turn.proposal && proposalPending && (
          <OrderCard order={turn.proposal} accent="amber" title="Orden propuesta: espera tu aprobación" className="card-enter">
            {turn.approval === "sending" ? (
              <p className="border-t border-line pt-3 text-sm text-amber">Enviando tu decisión…</p>
            ) : (
              <ResolveForm onResolve={(decision) => onResolve(turn.id, decision)} />
            )}
          </OrderCard>
        )}

        <ReviewNotice turn={turn} />

        {turn.error && (
          <div role="alert" className="flex max-w-[68ch] gap-2 rounded-md border border-fail/50 bg-fail/10 px-3 py-2 text-sm">
            <AlertTriangle aria-hidden className="mt-0.5 size-4 shrink-0 text-fail" />
            <p>{agentErrorText(turn.error.code, turn.error.message)}</p>
          </div>
        )}

        {turn.restored && turn.status === "done" && (
          <p className="flex items-center gap-1.5 text-xs text-muted">
            <Info aria-hidden className="size-3.5" />
            Conversación reabierta: solo se guardan la pregunta y la respuesta (sin recorrido ni citas).
          </p>
        )}

        <UsageFooter turn={turn} />

        {turn.status === "done" && turn.usage?.traceId && turn.text && (
          <FeedbackButtons key={turn.usage.traceId} traceId={turn.usage.traceId} conversationId={conversationId} />
        )}
      </div>
    </article>
  );
}
