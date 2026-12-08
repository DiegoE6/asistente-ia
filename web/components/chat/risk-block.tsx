"use client";

import { ChevronRight, Gauge } from "lucide-react";
import Link from "next/link";
import { useId, useState } from "react";

import { LevelBadge, RiskMeter } from "@/components/risk/risk-parts";
import { formatDay } from "@/lib/format";
import type { RiskEstimate } from "@/lib/types";

/** Fuente de una respuesta que usó riesgo_de_falla: modelo, versión y fecha de corte, con los
 *  equipos que vio el agente. Cerrado por defecto, como la consulta SQL. */
export function RiskBlock({ estimate }: { estimate: RiskEstimate }) {
  const [open, setOpen] = useState(false);
  const id = useId();
  const top = estimate.equipos.slice(0, 3);

  return (
    <section className="well text-sm" aria-label="Estimación de riesgo">
      <button
        type="button"
        onClick={() => setOpen(!open)}
        aria-expanded={open}
        aria-controls={id}
        className="flex w-full items-center gap-2 rounded-[5px] px-3 py-2 text-left"
      >
        <Gauge aria-hidden className="size-4 shrink-0 text-cyan" />
        <span className="min-w-0 flex-1">
          <span className="font-medium">Riesgo de falla</span>
          <span className="text-text-2">
            {" "}
            {top.map((e) => e.equipo).join(", ")}
            {estimate.equipos.length > top.length && "…"}
          </span>
        </span>
        <span className="shrink-0 font-mono text-xs text-text-2">
          {estimate.version} · corte {formatDay(estimate.fecha_corte)}
        </span>
        <ChevronRight aria-hidden className="chevron size-4 shrink-0 text-muted" />
      </button>
      <div id={id} className="expander" data-open={open}>
        <div>
          <div className="space-y-2 border-t border-line px-3 py-2">
            <ul className="divide-y divide-line/60">
              {estimate.equipos.map((risk) => (
                <li key={risk.equipo} className="flex flex-wrap items-start gap-x-3 gap-y-1 py-1.5">
                  <span className="w-14 font-mono font-medium">{risk.equipo}</span>
                  <RiskMeter probability={risk.probabilidad} level={risk.nivel} />
                  <LevelBadge level={risk.nivel} />
                  <span className="basis-full text-xs text-text-2 sm:basis-auto sm:flex-1">{risk.factores.join(" · ")}</span>
                </li>
              ))}
            </ul>
            <p className="text-xs text-muted">
              {estimate.aviso} Probabilidad de una correctiva en {estimate.horizonte_dias} días.{" "}
              <Link href="/riesgo" className="text-cyan underline-offset-2 hover:underline">
                Ver el ranking completo
              </Link>
            </p>
          </div>
        </div>
      </div>
    </section>
  );
}
