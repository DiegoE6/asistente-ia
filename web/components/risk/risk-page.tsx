"use client";

import { ChevronRight, FlaskConical, Gauge, TriangleAlert } from "lucide-react";
import { useId, useState } from "react";

import { Empty, ErrorNotice, Loading, PageHeader } from "@/components/ui/states";
import { formatDay, formatInt, formatPercent } from "@/lib/format";
import type { MetricInterval, RiskLevel, RiskReport } from "@/lib/types";
import { useApi } from "@/lib/use-api";

import { LevelBadge, MeterLegend, RiskMeter } from "./risk-parts";

type Filter = "todos" | Exclude<RiskLevel, "bajo">;
const FILTERS: { value: Filter; label: string }[] = [
  { value: "todos", label: "Todos" },
  { value: "alto", label: "Alto" },
  { value: "medio", label: "Medio y alto" },
];

const SPLIT_LABELS = { entrenamiento: "Entrenamiento", validacion: "Validación", prueba: "Prueba" } as const;

function n3(value: number): string {
  return value.toFixed(3);
}

function WithInterval({ metric }: { metric: MetricInterval }) {
  return (
    <>
      <span className="text-text">{n3(metric.valor)}</span>{" "}
      <span className="text-muted">
        [{n3(metric.ic95[0])}–{n3(metric.ic95[1])}]
      </span>
    </>
  );
}

function RankingTable({ report, filter }: { report: RiskReport; filter: Filter }) {
  const levels = report.metricas.niveles;
  const thresholds = { medio: levels.medio.umbral, alto: levels.alto.umbral };
  const shown = report.equipos.filter((e) =>
    filter === "todos" ? true : filter === "alto" ? e.nivel === "alto" : e.nivel !== "bajo",
  );
  if (shown.length === 0) {
    return <Empty title="Ningún equipo con ese nivel" icon={<Gauge className="size-6" aria-hidden />} />;
  }
  return (
    <div className="panel overflow-x-auto">
      <table className="w-full min-w-[52rem] text-sm">
        <caption className="sr-only">Equipos ordenados por probabilidad de falla en los próximos {report.horizonte_dias} días</caption>
        <thead className="text-left text-xs text-text-2">
          <tr className="border-b border-line">
            <th scope="col" className="w-10 px-3 py-2 text-right font-medium">#</th>
            <th scope="col" className="px-3 py-2 font-medium">Equipo</th>
            <th scope="col" className="px-3 py-2 font-medium">Criticidad</th>
            <th scope="col" className="px-3 py-2 font-medium">
              <span className="block">Probabilidad · {report.horizonte_dias} días</span>
              <MeterLegend thresholds={thresholds} />
            </th>
            <th scope="col" className="px-3 py-2 font-medium">Nivel</th>
            <th scope="col" className="px-3 py-2 font-medium">Fuera de lo normal (contra su propio historial)</th>
          </tr>
        </thead>
        <tbody>
          {shown.map((risk) => (
            <tr key={risk.equipo} className="border-b border-line/60 align-top last:border-0">
              <td className="px-3 py-2.5 text-right font-mono text-muted tabular-nums">
                {report.equipos.indexOf(risk) + 1}
              </td>
              <td className="px-3 py-2.5">
                <span className="block font-mono font-medium">{risk.equipo}</span>
                <span className="block text-xs text-text-2">{risk.nombre}</span>
              </td>
              <td className="px-3 py-2.5 font-mono">{risk.criticidad}</td>
              <td className="px-3 py-2.5">
                <RiskMeter probability={risk.probabilidad} level={risk.nivel} thresholds={thresholds} />
              </td>
              <td className="px-3 py-2.5">
                <LevelBadge level={risk.nivel} />
              </td>
              <td className="max-w-md px-3 py-2.5">
                <ul className="space-y-0.5 text-text-2">
                  {risk.factores.map((factor) => (
                    <li key={factor} className="leading-5">
                      {factor}
                    </li>
                  ))}
                </ul>
              </td>
            </tr>
          ))}
        </tbody>
      </table>
    </div>
  );
}

function HowMeasured({ report }: { report: RiskReport }) {
  const [open, setOpen] = useState(false);
  const id = useId();
  const m = report.metricas;
  const methods = Object.entries(m.comparacion_prueba);
  const test = m.division.prueba;

  return (
    <section className="panel text-sm" aria-labelledby={`${id}-titulo`}>
      <button
        type="button"
        onClick={() => setOpen(!open)}
        aria-expanded={open}
        aria-controls={id}
        className="flex w-full items-center gap-2 px-4 py-3 text-left"
      >
        <FlaskConical aria-hidden className="size-4 shrink-0 text-cyan" />
        <span id={`${id}-titulo`} className="flex-1 font-semibold">
          Cómo se midió
          <span className="font-normal text-text-2">
            {" "}
            · PR-AUC en prueba {n3(m.pr_auc_prueba.valor)} contra {n3(test.tasa_positivos)} de azar
          </span>
        </span>
        <ChevronRight aria-hidden className="chevron size-4 shrink-0 text-muted" />
      </button>
      <div id={id} className="expander" data-open={open}>
        <div>
          <div className="space-y-4 border-t border-line px-4 py-3">
            <p className="max-w-3xl text-text-2">
              Etiqueta: se abre una orden correctiva entre el día siguiente y {report.horizonte_dias} días después. División por
              tiempo con brechas de 14 días; la prueba ({formatDay(test.desde)} a {formatDay(test.hasta)}) se miró una sola vez y
              tiene {formatInt(test.fallas)} fallas. Exactitud (accuracy) no sirve aquí: con {formatPercent(1 - test.tasa_positivos)} de días sin
              falla, decir siempre &ldquo;no falla&rdquo; acierta {formatPercent(1 - test.tasa_positivos)} sin detectar nada. Entre corchetes, el
              intervalo de confianza del 95 % por bootstrap de semanas.
            </p>

            <div className="overflow-x-auto rounded border border-line">
              <table className="w-full min-w-[44rem] font-mono text-xs">
                <caption className="sr-only">Modelo contra líneas base en el conjunto de prueba</caption>
                <thead className="bg-raised text-left text-text-2">
                  <tr>
                    <th scope="col" className="px-2 py-1.5 font-medium">Método</th>
                    <th scope="col" className="px-2 py-1.5 font-medium">PR-AUC</th>
                    <th scope="col" className="px-2 py-1.5 font-medium">Precision@3</th>
                    <th scope="col" className="px-2 py-1.5 text-right font-medium">ROC-AUC</th>
                    <th scope="col" className="px-2 py-1.5 text-right font-medium">Precisión</th>
                    <th scope="col" className="px-2 py-1.5 text-right font-medium">Recall</th>
                    <th scope="col" className="px-2 py-1.5 text-right font-medium">Brier</th>
                  </tr>
                </thead>
                <tbody>
                  {methods.map(([name, metric], i) => (
                    <tr key={name} className={i === 0 ? "bg-amber/5" : "odd:bg-panel/40"}>
                      <th scope="row" className={`px-2 py-1.5 text-left font-normal ${i === 0 ? "text-text" : "text-text-2"}`}>
                        {name}
                      </th>
                      <td className="px-2 py-1.5 whitespace-nowrap tabular-nums"><WithInterval metric={metric.pr_auc} /></td>
                      <td className="px-2 py-1.5 whitespace-nowrap tabular-nums"><WithInterval metric={metric.precision_at_3} /></td>
                      <td className="px-2 py-1.5 text-right tabular-nums">{n3(metric.roc_auc)}</td>
                      <td className="px-2 py-1.5 text-right tabular-nums">{n3(metric.precision)}</td>
                      <td className="px-2 py-1.5 text-right tabular-nums">{n3(metric.recall)}</td>
                      <td className="px-2 py-1.5 text-right tabular-nums">{metric.brier === null ? "—" : metric.brier.toFixed(4)}</td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
            <p className="text-xs text-muted">
              Precisión y recall con el umbral que en validación atrapa el 80 % de las fallas. Brier de referencia (decir siempre la
              tasa de fallas): {m.brier_referencia_constante.toFixed(4)}. Precision@3: de los 3 equipos con más riesgo cada día,
              cuántos sí tuvieron falla.
            </p>

            <dl className="grid gap-3 sm:grid-cols-2">
              <div>
                <dt className="font-medium">Nivel alto: ≥ {formatPercent(m.niveles.alto.umbral)}</dt>
                <dd className="text-text-2">
                  En validación, {formatPercent(m.niveles.alto.precision_validacion)} de los marcados sí fallaron (precisión) y atrapó{" "}
                  {formatPercent(m.niveles.alto.recall_validacion)} de las fallas.
                </dd>
              </div>
              <div>
                <dt className="font-medium">Nivel medio: ≥ {formatPercent(m.niveles.medio.umbral)}</dt>
                <dd className="text-text-2">
                  El umbral más alto que en validación todavía atrapa {formatPercent(m.niveles.medio.recall_validacion)} de las fallas.
                </dd>
              </div>
            </dl>

            <div className="overflow-x-auto">
              <table className="w-full min-w-[30rem] font-mono text-xs">
                <caption className="sr-only">División por tiempo</caption>
                <thead className="text-left text-text-2">
                  <tr className="border-b border-line">
                    <th scope="col" className="px-2 py-1 font-medium">Conjunto</th>
                    <th scope="col" className="px-2 py-1 font-medium">Fechas</th>
                    <th scope="col" className="px-2 py-1 text-right font-medium">Días-equipo</th>
                    <th scope="col" className="px-2 py-1 text-right font-medium">Fallas (eventos)</th>
                  </tr>
                </thead>
                <tbody>
                  {(Object.keys(SPLIT_LABELS) as (keyof typeof SPLIT_LABELS)[]).map((key) => {
                    const part = m.division[key];
                    return (
                      <tr key={key}>
                        <th scope="row" className="px-2 py-1 text-left font-normal">{SPLIT_LABELS[key]}</th>
                        <td className="px-2 py-1 whitespace-nowrap text-text-2">
                          {formatDay(part.desde)} – {formatDay(part.hasta)}
                        </td>
                        <td className="px-2 py-1 text-right tabular-nums">{formatInt(part.filas)}</td>
                        <td className="px-2 py-1 text-right tabular-nums">{formatInt(part.fallas)}</td>
                      </tr>
                    );
                  })}
                </tbody>
              </table>
            </div>
          </div>
        </div>
      </div>
    </section>
  );
}

export function RiskPage() {
  const [filter, setFilter] = useState<Filter>("todos");
  const risk = useApi<RiskReport>("/v1/riesgo");
  const report = risk.data;

  return (
    <div className="mx-auto w-full max-w-6xl px-3 py-6 sm:px-5">
      <PageHeader
        title="Riesgo de falla"
        description="Qué equipos conviene revisar primero: probabilidad de que se abra una correctiva en los próximos 14 días, según el modelo predictivo. Solo para la planta de ejemplo."
      />

      {risk.loading && !report && <Loading rows={4} />}
      {risk.error && <ErrorNotice title="No se pudo estimar el riesgo" message={risk.error} onRetry={risk.reload} />}

      {report && (
        <div className="space-y-4">
          <div role="note" className="flex items-start gap-3 rounded-lg border border-warn/50 bg-warn/10 p-3 text-sm">
            <TriangleAlert aria-hidden className="mt-0.5 size-4 shrink-0 text-warn" />
            <p>
              <span className="font-semibold">Datos simulados.</span> {report.aviso}
            </p>
          </div>

          <div className="flex flex-wrap items-center justify-between gap-3">
            <dl className="flex flex-wrap gap-x-6 gap-y-1 text-sm">
              <div className="flex gap-1.5">
                <dt className="text-text-2">Modelo</dt>
                <dd className="font-mono">{report.version}</dd>
              </div>
              <div className="flex gap-1.5">
                <dt className="text-text-2">Fecha de corte</dt>
                <dd className="font-mono">{formatDay(report.fecha_corte)}</dd>
              </div>
              <div className="flex gap-1.5">
                <dt className="text-text-2">Horizonte</dt>
                <dd className="font-mono">{report.horizonte_dias} días</dd>
              </div>
            </dl>
            <div role="group" aria-label="Nivel de riesgo" className="flex rounded-md border border-line bg-inset p-0.5">
              {FILTERS.map((f) => (
                <button
                  key={f.value}
                  type="button"
                  aria-pressed={filter === f.value}
                  onClick={() => setFilter(f.value)}
                  className={`rounded px-2.5 py-1 text-sm transition-colors ${filter === f.value ? "bg-raised text-text shadow-sm" : "text-text-2 hover:text-text"}`}
                >
                  {f.label}
                </button>
              ))}
            </div>
          </div>

          <RankingTable report={report} filter={filter} />
          <p className="text-xs text-muted">
            Las marcas en cada barra son los umbrales de nivel medio ({formatPercent(report.metricas.niveles.medio.umbral)}) y alto (
            {formatPercent(report.metricas.niveles.alto.umbral)}). Para abrir una orden predictiva, pídesela al copiloto en el chat: queda
            en borrador hasta que una persona la confirme.
          </p>

          <HowMeasured report={report} />
        </div>
      )}
    </div>
  );
}
