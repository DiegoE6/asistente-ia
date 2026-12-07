"use client";

import { Activity, ThumbsDown, ThumbsUp } from "lucide-react";
import { useState } from "react";

import { Empty, ErrorNotice, Loading, PageHeader } from "@/components/ui/states";
import { bandCenter, niceTicks, scaleY } from "@/lib/chart-scale";
import { formatDateTime, formatInt, formatMs, formatUsd } from "@/lib/format";
import type { Metrics, MetricsDay, MetricsGroup } from "@/lib/types";
import { useApi } from "@/lib/use-api";

const RANGES = [1, 7, 30, 90] as const;

const ENDPOINT_LABELS: Record<string, string> = {
  v1: "Agente v1",
  v2: "Multi-agente v2",
  chat: "Chat",
  preguntar: "Preguntar al manual",
  reporte: "Reporte de falla",
  ocr: "OCR",
  alarma: "Alarma automática",
  otro: "Otro",
};

function shortDay(iso: string): string {
  const [, month, day] = iso.split("-").map(Number);
  return new Date(2000, month - 1, day).toLocaleDateString("es-MX", { day: "numeric", month: "short" });
}

function Tile({ label, value, hint }: { label: string; value: string; hint?: string }) {
  return (
    <div className="panel px-4 py-3">
      <p className="text-xs text-text-2">{label}</p>
      <p className="mt-1 font-mono text-2xl tabular-nums text-text">{value}</p>
      {hint && <p className="mt-0.5 text-xs text-muted">{hint}</p>}
    </div>
  );
}

const W = 560;
const H = 180;
const PAD = { top: 12, right: 12, bottom: 28, left: 64 };

/** Una serie por día: columnas (costo) o línea (latencia). Una sola escala, sin leyenda. */
function DayChart({
  title,
  days,
  value,
  format,
  kind,
}: {
  title: string;
  days: MetricsDay[];
  value: (d: MetricsDay) => number | null;
  format: (v: number) => string;
  kind: "bar" | "line";
}) {
  const [hover, setHover] = useState<number | null>(null);
  const values = days.map(value);
  const ticks = niceTicks(Math.max(0, ...values.map((v) => v ?? 0)));
  const top = ticks[ticks.length - 1];
  const plotW = W - PAD.left - PAD.right;
  const plotH = H - PAD.top - PAD.bottom;
  const x = (i: number) => PAD.left + bandCenter(i, days.length, plotW);
  const y = (v: number) => PAD.top + scaleY(v, top, plotH);
  const barW = Math.min(24, (plotW / days.length) * 0.6);
  const points = values.map((v, i) => (v === null ? null : ([x(i), y(v)] as const)));
  const path = points
    .filter((p): p is readonly [number, number] => p !== null)
    .map(([px, py], i) => `${i === 0 ? "M" : "L"}${px.toFixed(1)},${py.toFixed(1)}`)
    .join(" ");
  const labelEvery = Math.ceil(days.length / 7);
  const hovered = hover === null ? null : days[hover];

  return (
    <figure className="panel p-4">
      <figcaption className="mb-1 flex items-baseline justify-between gap-3">
        <span className="text-sm font-semibold">{title}</span>
        <span className="font-mono text-xs text-text-2" aria-live="polite">
          {hovered ? `${shortDay(hovered.dia)}: ${value(hovered) === null ? "sin datos" : format(value(hovered) as number)}` : " "}
        </span>
      </figcaption>
      <svg viewBox={`0 0 ${W} ${H}`} className="h-auto w-full" role="img" aria-label={title} onMouseLeave={() => setHover(null)}>
        {ticks.map((t) => (
          <g key={t}>
            <line x1={PAD.left} x2={W - PAD.right} y1={y(t)} y2={y(t)} stroke="var(--line)" strokeWidth={1} />
            <text x={PAD.left - 8} y={y(t)} dy="0.32em" textAnchor="end" className="fill-muted font-mono text-[10px]">
              {format(t)}
            </text>
          </g>
        ))}
        {kind === "bar" &&
          values.map((v, i) => {
            if (!v) return null;
            const h = PAD.top + plotH - y(v);
            const r = Math.min(4, h, barW / 2);
            const left = x(i) - barW / 2;
            const base = PAD.top + plotH;
            // Esquinas redondeadas solo arriba (el extremo del dato); la base queda recta.
            const d = `M${left},${base} V${base - h + r} Q${left},${base - h} ${left + r},${base - h} H${left + barW - r} Q${left + barW},${base - h} ${left + barW},${base - h + r} V${base} Z`;
            return <path key={days[i].dia} d={d} fill="var(--cyan)" opacity={hover === null || hover === i ? 1 : 0.5} />;
          })}
        {kind === "line" && path && (
          <>
            <path d={path} fill="none" stroke="var(--cyan)" strokeWidth={2} strokeLinejoin="round" strokeLinecap="round" />
            {points.map((p, i) =>
              p ? <circle key={days[i].dia} cx={p[0]} cy={p[1]} r={hover === i ? 5 : 4} fill="var(--cyan)" stroke="var(--panel)" strokeWidth={2} /> : null,
            )}
          </>
        )}
        {days.map((d, i) =>
          i % labelEvery === 0 ? (
            <text key={d.dia} x={x(i)} y={H - 8} textAnchor="middle" className="fill-muted font-mono text-[10px]">
              {shortDay(d.dia)}
            </text>
          ) : null,
        )}
        {/* Zonas de hover más anchas que la marca: toda la banda del día. */}
        {days.map((d, i) => (
          <rect
            key={d.dia}
            x={PAD.left + (i * plotW) / days.length}
            y={PAD.top}
            width={plotW / days.length}
            height={plotH}
            fill="transparent"
            onMouseEnter={() => setHover(i)}
          >
            <title>{`${shortDay(d.dia)}: ${value(d) === null ? "sin datos" : format(value(d) as number)}`}</title>
          </rect>
        ))}
      </svg>
    </figure>
  );
}

function GroupTable({ title, rows, label }: { title: string; rows: MetricsGroup[]; label: (name: string) => string }) {
  const max = Math.max(0, ...rows.map((r) => r.costo_usd));
  return (
    <section className="panel p-4" aria-label={title}>
      <h3 className="mb-2 text-sm font-semibold">{title}</h3>
      <table className="w-full text-sm">
        <thead>
          <tr className="text-left text-xs text-text-2">
            <th scope="col" className="pb-1 font-medium">Nombre</th>
            <th scope="col" className="pb-1 text-right font-medium">Preguntas</th>
            <th scope="col" className="pb-1 text-right font-medium">Llamadas</th>
            <th scope="col" className="pb-1 pl-3 font-medium">Costo</th>
          </tr>
        </thead>
        <tbody>
          {rows.map((r) => (
            <tr key={r.nombre} className="border-t border-line">
              <td className="py-1.5">{label(r.nombre)}</td>
              <td className="py-1.5 text-right font-mono tabular-nums">{formatInt(r.preguntas)}</td>
              <td className="py-1.5 text-right font-mono tabular-nums">{formatInt(r.llamadas)}</td>
              <td className="py-1.5 pl-3">
                <span className="flex items-center gap-2">
                  <span aria-hidden className="h-2 rounded-r-sm bg-cyan" style={{ width: `${max ? Math.max(2, (r.costo_usd / max) * 80) : 0}px` }} />
                  <span className="font-mono text-xs tabular-nums">{formatUsd(r.costo_usd)}</span>
                </span>
              </td>
            </tr>
          ))}
        </tbody>
      </table>
    </section>
  );
}

function DayTable({ days }: { days: MetricsDay[] }) {
  return (
    <details className="text-sm">
      <summary className="cursor-pointer text-text-2 hover:text-text">Ver los datos por día en tabla</summary>
      <table className="mt-2 w-full max-w-xl text-sm">
        <thead>
          <tr className="text-left text-xs text-text-2">
            <th scope="col" className="font-medium">Día</th>
            <th scope="col" className="text-right font-medium">Preguntas</th>
            <th scope="col" className="text-right font-medium">Costo</th>
            <th scope="col" className="text-right font-medium">Latencia p95</th>
          </tr>
        </thead>
        <tbody>
          {days.map((d) => (
            <tr key={d.dia} className="border-t border-line font-mono text-xs tabular-nums">
              <td className="py-1 font-sans">{shortDay(d.dia)}</td>
              <td className="py-1 text-right">{formatInt(d.preguntas)}</td>
              <td className="py-1 text-right">{formatUsd(d.costo_usd)}</td>
              <td className="py-1 text-right">{d.latencia_p95_ms === null ? "—" : formatMs(d.latencia_p95_ms)}</td>
            </tr>
          ))}
        </tbody>
      </table>
    </details>
  );
}

export function MetricsPage() {
  const [days, setDays] = useState<(typeof RANGES)[number]>(7);
  const metrics = useApi<Metrics>(`/v1/metricas?dias=${days}`);
  const m = metrics.data;
  const s = m?.resumen;
  const votes = m ? m.feedback.positivos + m.feedback.negativos : 0;

  return (
    <div className="mx-auto w-full max-w-5xl px-3 py-6 sm:px-5">
      <PageHeader
        title="Métricas"
        description="Costo, latencia y calidad de las respuestas, desde la bitácora de llamadas a Claude. Una pregunta = una petición (su trace id)."
      >
        <div role="group" aria-label="Periodo" className="flex gap-1">
          {RANGES.map((r) => (
            <button
              key={r}
              type="button"
              aria-pressed={days === r}
              onClick={() => setDays(r)}
              className={`rounded-md border px-2.5 py-1 font-mono text-xs ${days === r ? "border-amber text-amber" : "border-line text-text-2 hover:text-text"}`}
            >
              {r === 1 ? "24 h" : `${r} días`}
            </button>
          ))}
        </div>
      </PageHeader>

      {metrics.loading && !m && <Loading rows={3} />}
      {metrics.error && <ErrorNotice message={metrics.error} onRetry={metrics.reload} />}
      {m && s && s.preguntas === 0 && (
        <Empty title="Sin llamadas en este periodo" icon={<Activity aria-hidden className="size-6" />}>
          Haz preguntas en el chat: cada llamada a Claude queda en la bitácora con su costo y latencia.
        </Empty>
      )}

      {m && s && s.preguntas > 0 && (
        <div className="space-y-6">
          <div className="grid grid-cols-2 gap-3 md:grid-cols-4">
            <Tile label="Preguntas" value={formatInt(s.preguntas)} hint={`${formatInt(s.llamadas)} llamadas a Claude`} />
            <Tile label="Costo por pregunta" value={formatUsd(s.costo_por_pregunta_usd).replace(" USD", "")} hint={`Total ${formatUsd(s.costo_usd)}`} />
            <Tile
              label="Latencia p50 / p95"
              value={s.latencia_p50_ms === null ? "—" : formatMs(s.latencia_p50_ms)}
              hint={s.latencia_p95_ms === null ? undefined : `p95 ${formatMs(s.latencia_p95_ms)} (tiempo en Claude)`}
            />
            <Tile label="Entrada leída de caché" value={`${s.cache_lectura_pct.toLocaleString("es-MX")} %`} hint={s.errores ? `${formatInt(s.errores)} llamadas con error` : "Sin errores"} />
          </div>

          <div className="grid gap-3 lg:grid-cols-2">
            {/* toPrecision(3) sin ceros de más: $0.0075, $0.01, $0.015 (cada tick distinto). */}
            <DayChart title="Costo por día (USD)" days={m.por_dia} value={(d) => d.costo_usd} format={(v) => `$${Number(v.toPrecision(3))}`} kind="bar" />
            <DayChart
              title="Latencia p95 por día (segundos)"
              days={m.por_dia}
              value={(d) => d.latencia_p95_ms}
              format={(v) => `${Number((v / 1000).toPrecision(3))} s`}
              kind="line"
            />
          </div>
          <DayTable days={m.por_dia} />

          <div className="grid gap-3 lg:grid-cols-2">
            <GroupTable title="Por modelo" rows={m.por_modelo} label={(n) => n.replace("claude-", "")} />
            <GroupTable title="Por endpoint" rows={m.por_endpoint} label={(n) => ENDPOINT_LABELS[n] ?? n} />
          </div>

          <section className="panel p-4" aria-labelledby="iteraciones">
            <h3 id="iteraciones" className="mb-2 text-sm font-semibold">Preguntas con más llamadas a Claude</h3>
            <ol className="space-y-1.5 text-sm">
              {m.mas_iteraciones.map((q) => (
                <li key={q.trace_id} className="flex items-baseline gap-3 border-t border-line pt-1.5 first:border-0 first:pt-0">
                  <span className="w-10 shrink-0 text-right font-mono tabular-nums text-amber">{q.iteraciones}×</span>
                  <span className="min-w-0 flex-1 truncate" title={q.pregunta ?? undefined}>
                    {q.pregunta ?? <span className="text-muted">(pregunta no guardada)</span>}
                  </span>
                  <span className="shrink-0 text-xs text-muted">{ENDPOINT_LABELS[q.endpoint] ?? q.endpoint}</span>
                  <span className="shrink-0 font-mono text-xs tabular-nums text-text-2">{formatUsd(q.costo_usd)}</span>
                </li>
              ))}
            </ol>
          </section>

          <section className="panel p-4" aria-labelledby="feedback">
            <h3 id="feedback" className="mb-2 flex flex-wrap items-center gap-3 text-sm font-semibold">
              Feedback
              <span className="inline-flex items-center gap-1 font-mono text-xs font-normal text-text-2">
                <ThumbsUp aria-label="Me sirvió" className="size-3.5 text-ok" /> {formatInt(m.feedback.positivos)}
              </span>
              <span className="inline-flex items-center gap-1 font-mono text-xs font-normal text-text-2">
                <ThumbsDown aria-label="No me sirvió" className="size-3.5 text-fail" /> {formatInt(m.feedback.negativos)}
              </span>
              {votes > 0 && (
                <span className="font-mono text-xs font-normal text-muted">
                  {Math.round((100 * m.feedback.positivos) / votes)} % positivas
                </span>
              )}
            </h3>
            {m.feedback.ultimos_negativos.length === 0 ? (
              <p className="text-sm text-text-2">Ninguna respuesta marcada con 👎 en este periodo.</p>
            ) : (
              <ul className="space-y-2 text-sm">
                {m.feedback.ultimos_negativos.map((n) => (
                  <li key={n.trace_id} className="border-t border-line pt-2 first:border-0 first:pt-0">
                    <p className="font-medium">{n.pregunta ?? <span className="text-muted">(pregunta no guardada)</span>}</p>
                    <p className="text-text-2">{n.comentario ?? "Sin comentario"}</p>
                    <p className="font-mono text-xs text-muted">
                      {formatDateTime(n.actualizado_en)} · {n.trace_id}
                    </p>
                  </li>
                ))}
              </ul>
            )}
          </section>
        </div>
      )}
    </div>
  );
}
