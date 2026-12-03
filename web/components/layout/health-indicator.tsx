"use client";

import { useEffect, useRef, useState } from "react";

import { apiFetch } from "@/lib/api";
import type { Health } from "@/lib/types";

const POLL_MS = 30_000;

type Level = "ok" | "warn" | "fail" | "pending";

interface Status {
  level: Level;
  label: string;
  health?: Health;
}

function statusOf(health: Health | null, failed: boolean): Status {
  if (failed) return { level: "fail", label: "API sin conexión" };
  if (!health) return { level: "pending", label: "Revisando…" };
  if (health.database !== "ok") return { level: "fail", label: "Sin base de datos", health };
  if (health.ia !== "configurada") return { level: "warn", label: "Sin clave de IA", health };
  if (health.indice !== "al día") return { level: "warn", label: "Índice pendiente", health };
  return { level: "ok", label: "En línea", health };
}

const LED_STATE: Record<Level, string | undefined> = { ok: "ok", warn: "warn", fail: "fail", pending: undefined };

export function HealthIndicator() {
  const [health, setHealth] = useState<Health | null>(null);
  const [failed, setFailed] = useState(false);
  const [open, setOpen] = useState(false);
  const wrapper = useRef<HTMLDivElement>(null);

  useEffect(() => {
    let active = true;
    async function check() {
      try {
        const result = await apiFetch<Health>("/health", { cache: "no-store" });
        if (!active) return;
        setHealth(result);
        setFailed(false);
      } catch {
        if (active) setFailed(true);
      }
    }
    check();
    const timer = setInterval(check, POLL_MS);
    return () => {
      active = false;
      clearInterval(timer);
    };
  }, []);

  useEffect(() => {
    if (!open) return;
    function onKey(event: KeyboardEvent) {
      if (event.key === "Escape") setOpen(false);
    }
    function onClick(event: MouseEvent) {
      if (!wrapper.current?.contains(event.target as Node)) setOpen(false);
    }
    document.addEventListener("keydown", onKey);
    document.addEventListener("mousedown", onClick);
    return () => {
      document.removeEventListener("keydown", onKey);
      document.removeEventListener("mousedown", onClick);
    };
  }, [open]);

  const status = statusOf(health, failed);
  const rows: [string, string][] = status.health
    ? [
        ["Base de datos", status.health.database],
        ["IA (Anthropic)", status.health.ia],
        ["Índice de manuales", status.health.indice],
      ]
    : [["API", failed ? "no responde en /api/health" : "esperando respuesta"]];

  return (
    <div ref={wrapper} className="relative">
      <button
        type="button"
        onClick={() => setOpen((v) => !v)}
        aria-expanded={open}
        aria-controls="estado-sistema"
        className="btn btn-ghost min-h-9 gap-2 px-2.5 font-medium"
      >
        <span className="led" data-state={LED_STATE[status.level]} aria-hidden />
        <span className="text-xs max-sm:sr-only" role="status">
          {status.label}
        </span>
      </button>
      {open && (
        <div
          id="estado-sistema"
          className="panel popover-enter absolute right-0 top-11 z-40 w-72 p-3 text-sm shadow-[var(--shadow)]"
        >
          <p className="mb-2 font-semibold">Estado del sistema</p>
          <dl className="space-y-1.5">
            {rows.map(([name, value]) => (
              <div key={name} className="flex items-baseline justify-between gap-3">
                <dt className="text-text-2">{name}</dt>
                <dd className="text-right font-mono text-xs">{value}</dd>
              </div>
            ))}
          </dl>
          {status.health?.ia === "sin clave" && (
            <p className="mt-3 border-t border-line pt-2 text-xs text-text-2">
              Sin <span className="font-mono">ANTHROPIC_API_KEY</span> en el .env del backend, el chat y el OCR responden 503.
            </p>
          )}
          {failed && (
            <p className="mt-3 border-t border-line pt-2 text-xs text-text-2">
              Levanta la API con <span className="font-mono">uv run fastapi dev app/main.py</span>.
            </p>
          )}
        </div>
      )}
    </div>
  );
}
