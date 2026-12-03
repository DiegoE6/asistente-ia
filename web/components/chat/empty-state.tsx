"use client";

import { DuotonePhoto } from "@/components/ui/photo";
import { PANEL_PHOTO, photoForType } from "@/lib/labels";

const EXAMPLES = [
  { type: "Extrusora", code: "EX-03", text: "¿Qué significa la alarma E-214 en la EX-03 y cuántas veces ha salido este año?" },
  { type: "Inyectora", code: "IN-02", text: "¿Cuántas correctivas tuvo la IN-02 en 2026 y cuál fue la falla más común?" },
  { type: "Compresor", code: "CO-01", text: "¿Cada cuánto se le da mantenimiento al compresor CO-01 según el manual?" },
  { type: "Chiller", code: "CH-01", text: "Abre una orden preventiva para el chiller CH-01 por baja presión de agua helada." },
] as const;

export function EmptyState({ onPick, disabled }: { onPick: (question: string) => void; disabled?: boolean }) {
  return (
    <div className="mx-auto w-full max-w-3xl space-y-6 py-6">
      <div className="panel overflow-hidden">
        <DuotonePhoto photo={PANEL_PHOTO} sizes="(min-width: 1024px) 768px, 100vw" className="h-28 sm:h-36" priority />
        <div className="space-y-1 p-4 sm:p-5">
          <h1 className="text-2xl font-semibold">¿Qué equipo te está fallando?</h1>
          <p className="text-text-2">
            Pregunta por una alarma, una falla o un equipo. Respondo con el manual (con cita a la página) y con el historial de la
            planta (en solo lectura), y puedo proponer una orden de trabajo que tú apruebas.
          </p>
        </div>
      </div>
      <div>
        <h2 className="mb-2 text-sm font-medium text-text-2">Prueba con</h2>
        <ul className="grid gap-2 sm:grid-cols-2">
          {EXAMPLES.map((example) => (
            <li key={example.code}>
              <button
                type="button"
                disabled={disabled}
                onClick={() => onPick(example.text)}
                className="panel group flex h-full w-full items-stretch gap-3 overflow-hidden p-0 text-left transition-[border-color,transform] duration-150 ease-[var(--ease-out)] hover:border-amber/60 active:scale-[0.98] disabled:opacity-60 motion-reduce:active:scale-100"
              >
                <DuotonePhoto photo={photoForType(example.type)} sizes="96px" className="w-20 shrink-0 sm:w-24" decorative />
                <span className="flex min-w-0 flex-col justify-center gap-0.5 py-2.5 pr-3">
                  <span className="font-mono text-xs text-cyan">{example.code}</span>
                  <span className="text-sm leading-5">{example.text}</span>
                </span>
              </button>
            </li>
          ))}
        </ul>
      </div>
    </div>
  );
}
