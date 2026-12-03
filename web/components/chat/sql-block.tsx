"use client";

import { ChevronRight, Database } from "lucide-react";
import { Fragment, useId, useState } from "react";

import type { SqlRun } from "@/lib/chat-reducer";
import { formatCell, formatInt } from "@/lib/format";

const KEYWORDS =
  /\b(select|from|where|and|or|not|group by|order by|having|limit|offset|join|left join|inner join|on|as|count|sum|avg|min|max|distinct|case|when|then|else|end|with|in|like|between|is|null|desc|asc|strftime|date|julianday|round|coalesce|union|all)\b/gi;

/** Resalta palabras clave en cian. Sin librerías: basta con partir el texto por la regex. */
function highlight(sql: string) {
  const parts = sql.split(KEYWORDS);
  return parts.map((part, i) =>
    i % 2 === 1 ? (
      <span key={i} className="text-cyan">
        {part}
      </span>
    ) : (
      <Fragment key={i}>{part}</Fragment>
    ),
  );
}

export function SqlBlock({ run }: { run: SqlRun }) {
  const [open, setOpen] = useState(false);
  const id = useId();
  const sample = run.sample ?? [];
  const failed = Boolean(run.error);

  return (
    <section className="well text-sm" aria-label="Consulta SQL">
      <button
        type="button"
        onClick={() => setOpen(!open)}
        aria-expanded={open}
        aria-controls={id}
        className="flex w-full items-center gap-2 rounded-[5px] px-3 py-2 text-left"
      >
        <Database aria-hidden className={`size-4 shrink-0 ${failed ? "text-fail" : "text-cyan"}`} />
        <span className="min-w-0 flex-1">
          <span className="font-medium">Consulta SQL</span>
          <span className="text-text-2"> {run.purpose}</span>
        </span>
        <span className={`shrink-0 font-mono text-xs ${failed ? "text-fail" : "text-text-2"}`}>
          {failed ? "falló" : `${formatInt(run.rows ?? 0)} ${run.rows === 1 ? "fila" : "filas"}${run.truncated ? "+" : ""}`}
        </span>
        <ChevronRight aria-hidden className="chevron size-4 shrink-0 text-muted" />
      </button>
      <div id={id} className="expander" data-open={open}>
        <div>
          <div className="space-y-2 border-t border-line px-3 py-2">
            <pre className="overflow-x-auto font-mono text-xs leading-5 whitespace-pre-wrap text-text">{highlight(run.query)}</pre>
            {failed && <p className="font-mono text-xs text-fail">{run.error}</p>}
            {!failed && run.columns && run.columns.length > 0 && (
              <>
                <div className="max-h-72 overflow-auto rounded border border-line">
                  <table className="w-full border-collapse font-mono text-xs">
                    <thead className="sticky top-0 bg-raised">
                      <tr>
                        {run.columns.map((column) => (
                          <th key={column} scope="col" className="border-b border-line px-2 py-1 text-left font-medium text-text-2">
                            {column}
                          </th>
                        ))}
                      </tr>
                    </thead>
                    <tbody>
                      {sample.map((row, r) => (
                        <tr key={r} className="odd:bg-panel/40">
                          {row.map((cell, c) => (
                            <td key={c} className={`px-2 py-1 align-top whitespace-nowrap ${typeof cell === "number" ? "text-right text-cyan tabular-nums" : ""}`}>
                              {formatCell(cell)}
                            </td>
                          ))}
                        </tr>
                      ))}
                    </tbody>
                  </table>
                </div>
                <p className="text-xs text-muted">
                  {sample.length < (run.rows ?? 0)
                    ? `Mostrando ${formatInt(sample.length)} de ${formatInt(run.rows ?? 0)} filas`
                    : `${formatInt(sample.length)} ${sample.length === 1 ? "fila" : "filas"}`}
                  {run.truncated && " (el resultado se recortó al límite de filas)"}
                </p>
              </>
            )}
          </div>
        </div>
      </div>
    </section>
  );
}
