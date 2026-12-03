"use client";

import { Check, X } from "lucide-react";
import { useId, useState, type FormEvent } from "react";

import { errorMessage } from "@/lib/api";

const NAME_KEY = "nombre_tecnico";

function savedName(): string {
  try {
    return localStorage.getItem(NAME_KEY) ?? "";
  } catch {
    return "";
  }
}

export interface Decision {
  aprobado: boolean;
  resuelto_por: string;
  comentario: string | null;
}

/** Nombre (obligatorio), comentario opcional y los dos botones. Se usa para aprobar/rechazar en v2
 *  (con comentario) y para confirmar/descartar borradores de v1 (sin comentario). */
export function ResolveForm({
  onResolve,
  approveLabel = "Aprobar",
  rejectLabel = "Rechazar",
  withComment = true,
  disabled = false,
}: {
  onResolve: (decision: Decision) => Promise<void>;
  approveLabel?: string;
  rejectLabel?: string;
  withComment?: boolean;
  disabled?: boolean;
}) {
  // Inicialización perezosa: el nombre guardado se lee una vez, solo en el navegador.
  const [name, setName] = useState(() => (typeof window === "undefined" ? "" : savedName()));
  const [comment, setComment] = useState("");
  const [busy, setBusy] = useState<"approve" | "reject" | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [touched, setTouched] = useState(false);
  const id = useId();
  const nameMissing = name.trim() === "";

  async function decide(aprobado: boolean, event?: FormEvent) {
    event?.preventDefault();
    setTouched(true);
    if (nameMissing) return;
    setBusy(aprobado ? "approve" : "reject");
    setError(null);
    try {
      localStorage.setItem(NAME_KEY, name.trim());
    } catch {
      // sin localStorage no se recuerda el nombre; no importa
    }
    try {
      await onResolve({ aprobado, resuelto_por: name.trim(), comentario: comment.trim() || null });
    } catch (err) {
      setError(errorMessage(err));
    } finally {
      setBusy(null);
    }
  }

  const locked = disabled || busy !== null;

  return (
    <form onSubmit={(e) => decide(true, e)} className="space-y-3 border-t border-line pt-3" noValidate>
      <div className={withComment ? "grid gap-3 sm:grid-cols-[minmax(0,14rem)_1fr]" : "max-w-xs"}>
        <div>
          <label htmlFor={`${id}-nombre`} className="label">
            Tu nombre
          </label>
          <input
            id={`${id}-nombre`}
            className="field"
            value={name}
            onChange={(e) => setName(e.target.value)}
            maxLength={100}
            autoComplete="name"
            required
            aria-invalid={touched && nameMissing}
            aria-describedby={touched && nameMissing ? `${id}-falta` : undefined}
            disabled={locked}
          />
          {touched && nameMissing && (
            <p id={`${id}-falta`} className="mt-1 text-xs text-fail">
              Escribe tu nombre: queda registrado quién decidió.
            </p>
          )}
        </div>
        {withComment && (
          <div>
            <label htmlFor={`${id}-comentario`} className="label">
              Comentario (opcional)
            </label>
            <input
              id={`${id}-comentario`}
              className="field"
              value={comment}
              onChange={(e) => setComment(e.target.value)}
              maxLength={1000}
              disabled={locked}
            />
          </div>
        )}
      </div>
      {error && (
        <p role="alert" className="text-sm text-fail">
          {error}
        </p>
      )}
      <div className="flex flex-wrap gap-2">
        <button type="submit" className="btn btn-primary" disabled={locked}>
          <Check aria-hidden className="size-4" />
          {busy === "approve" ? "Enviando…" : approveLabel}
        </button>
        <button type="button" className="btn btn-outline" disabled={locked} onClick={() => decide(false)}>
          <X aria-hidden className="size-4" />
          {busy === "reject" ? "Enviando…" : rejectLabel}
        </button>
      </div>
    </form>
  );
}
