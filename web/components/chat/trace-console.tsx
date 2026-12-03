"use client";

import { ChevronRight } from "lucide-react";
import { useId, useState } from "react";

import { traceSummary, type StepStatus, type ToolCall, type TraceStep, type Turn } from "@/lib/chat-reducer";
import { formatMs, formatSeconds } from "@/lib/format";
import { nodeLabel, toolLabel } from "@/lib/labels";

const STATUS_TEXT: Record<StepStatus, string> = {
  running: "en curso",
  ok: "listo",
  fail: "falló",
  paused: "en pausa",
};

function Led({ status }: { status: StepStatus }) {
  return <span className="led" data-state={status} aria-hidden />;
}

function ToolLine({ tool }: { tool: ToolCall }) {
  return (
    <li className="trace-enter flex items-baseline gap-2 pl-4">
      <span className="translate-y-[-1px] self-center">
        <Led status={tool.status} />
      </span>
      <span className="min-w-0 flex-1 truncate">
        <span className="text-text-2">{toolLabel(tool.name)}</span>
        {tool.summary && <span className="text-muted"> {tool.summary}</span>}
        <span className="sr-only"> ({STATUS_TEXT[tool.status]})</span>
      </span>
      {tool.ms !== undefined && <span className="shrink-0 text-muted tabular-nums">{formatMs(tool.ms)}</span>}
    </li>
  );
}

function StepBlock({ step }: { step: TraceStep }) {
  const label = step.kind === "node" ? nodeLabel(step.name) : toolLabel(step.name);
  return (
    <div className="trace-enter min-w-0 flex-1">
      <div className="flex items-baseline gap-2">
        <span aria-hidden className="text-muted">
          &gt;
        </span>
        <span className="self-center">
          <Led status={step.status} />
        </span>
        <span className={`min-w-0 flex-1 truncate ${step.status === "running" ? "text-amber" : "text-text"}`}>
          {label}
          {step.summary && <span className="text-muted"> {step.summary}</span>}
          <span className="sr-only"> ({STATUS_TEXT[step.status]})</span>
        </span>
        {step.ms !== undefined && <span className="shrink-0 text-muted tabular-nums">{formatMs(step.ms)}</span>}
      </div>
      {step.tools.length > 0 && <ul className="mt-0.5 space-y-0.5">{step.tools.map((t) => <ToolLine key={t.id} tool={t} />)}</ul>}
    </div>
  );
}

/** Recorrido del agente como consola: un renglón por paso; los pasos en paralelo, lado a lado. */
export function TraceConsole({ turn }: { turn: Turn }) {
  const running = turn.status === "streaming";
  // Abierto mientras corre; al terminar se pliega a una línea, salvo que la persona lo abra.
  const [userOpen, setUserOpen] = useState<boolean | null>(null);
  const open = userOpen ?? running;
  const id = useId();
  if (turn.rows.length === 0) return null;
  const { steps, seconds } = traceSummary(turn);

  return (
    <section aria-label="Recorrido del agente" className="well font-mono text-xs leading-5">
      <button
        type="button"
        onClick={() => setUserOpen(!open)}
        aria-expanded={open}
        aria-controls={id}
        className="flex w-full items-center gap-2 rounded-[5px] px-3 py-1.5 text-left text-text-2 hover:text-text"
      >
        <span aria-hidden className="text-muted">
          &gt;
        </span>
        <span className="flex-1">
          {running ? (
            <span className="text-amber">Trabajando… {steps} {steps === 1 ? "paso" : "pasos"}</span>
          ) : (
            <>
              {steps} {steps === 1 ? "paso" : "pasos"}
              {seconds !== null && ` en ${formatSeconds(seconds)}`}
            </>
          )}
        </span>
        <ChevronRight aria-hidden className="chevron size-3.5" />
      </button>
      <div id={id} className="expander" data-open={open}>
        <div>
          <div className="space-y-1 border-t border-line px-3 py-2">
            {turn.rows.map((row) =>
              row.length === 1 ? (
                <StepBlock key={row[0].key} step={row[0]} />
              ) : (
                <div key={row[0].key}>
                  <span className="block text-muted">en paralelo</span>
                  <div className="flex flex-col gap-1 border-l border-dashed border-line pl-2 sm:flex-row sm:gap-4">
                    {row.map((step) => (
                      <StepBlock key={step.key} step={step} />
                    ))}
                  </div>
                </div>
              ),
            )}
          </div>
        </div>
      </div>
    </section>
  );
}
