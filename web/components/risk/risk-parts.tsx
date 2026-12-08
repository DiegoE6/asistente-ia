// Piezas del riesgo de falla (fase 12) que comparten la página /riesgo y el bloque del chat.

import { formatPercent } from "@/lib/format";
import { RISK_LEVEL_LABELS } from "@/lib/labels";
import type { RiskLevel } from "@/lib/types";

// Estado = color reservado + LED + texto: el nivel nunca depende solo del color.
const LEVEL_LED: Record<RiskLevel, string | undefined> = { alto: "fail", medio: "warn", bajo: undefined };
const LEVEL_TEXT: Record<RiskLevel, string> = {
  alto: "text-fail border-fail/50",
  medio: "text-warn border-warn/50",
  bajo: "text-text-2 border-line",
};
const LEVEL_FILL: Record<RiskLevel, string> = { alto: "bg-fail", medio: "bg-warn", bajo: "bg-muted" };

export function LevelBadge({ level }: { level: RiskLevel }) {
  return (
    <span className={`inline-flex items-center gap-1.5 rounded border px-1.5 text-xs font-medium whitespace-nowrap ${LEVEL_TEXT[level]}`}>
      <span className="led" data-state={LEVEL_LED[level]} aria-hidden />
      {RISK_LEVEL_LABELS[level]}
    </span>
  );
}

/** Leyenda de las marcas del medidor (fase 13): la misma raya, con su umbral. */
export function MeterLegend({ thresholds }: { thresholds: { medio: number; alto: number } }) {
  return (
    <span className="flex items-center gap-3 text-[11px] font-normal text-muted">
      {(["medio", "alto"] as const).map((name) => (
        <span key={name} className="flex items-center gap-1">
          <span aria-hidden className="inline-block h-3 w-px bg-text-2/70" />
          {name} ≥ {formatPercent(thresholds[name])}
        </span>
      ))}
    </span>
  );
}

/** Medidor horizontal 0–100 % con las marcas de los umbrales de nivel (medio y alto). */
export function RiskMeter({
  probability,
  level,
  thresholds,
}: {
  probability: number;
  level: RiskLevel;
  thresholds?: { medio: number; alto: number };
}) {
  const pct = Math.min(Math.max(probability, 0), 1) * 100;
  return (
    <div className="flex items-center gap-2">
      <div
        role="meter"
        aria-valuemin={0}
        aria-valuemax={100}
        aria-valuenow={Math.round(pct)}
        aria-label="Probabilidad de falla en 14 días"
        className="relative h-2 w-28 shrink-0 rounded-full bg-inset sm:w-40"
      >
        <div className={`h-full rounded-full ${LEVEL_FILL[level]}`} style={{ width: `${pct}%` }} />
        {thresholds &&
          (["medio", "alto"] as const).map((name) => (
            <span
              key={name}
              aria-hidden
              title={`Umbral ${name}: ${formatPercent(thresholds[name])}`}
              className="absolute -inset-y-0.5 w-px bg-text-2/70"
              style={{ left: `${thresholds[name] * 100}%` }}
            />
          ))}
      </div>
      <span className="w-11 text-right font-mono text-sm tabular-nums">{formatPercent(probability)}</span>
    </div>
  );
}
