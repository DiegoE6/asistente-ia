"use client";

import { Upload } from "lucide-react";
import { useId, useRef, useState, type FormEvent, type ReactNode } from "react";

import { API_BASE, errorFromResponse, errorMessage } from "@/lib/api";
import { formatBytes } from "@/lib/format";

const MAX_MB = 50; // igual que MAX_UPLOAD_MB del backend

/** Sube un archivo con multipart/form-data. `extra` son campos adicionales del formulario. */
export async function uploadFile<T>(path: string, file: File, extra: Record<string, string> = {}): Promise<T> {
  const body = new FormData();
  body.append("file", file);
  for (const [key, value] of Object.entries(extra)) if (value) body.append(key, value);
  const response = await fetch(`${API_BASE}${path}`, { method: "POST", body });
  if (!response.ok) throw await errorFromResponse(response);
  return (await response.json()) as T;
}

export function UploadForm({
  accept,
  hint,
  onUpload,
  children,
  label = "Archivo",
}: {
  accept: string;
  hint: string;
  onUpload: (file: File, form: FormData) => Promise<void>;
  /** Campos extra (se leen del FormData del formulario). */
  children?: ReactNode;
  label?: string;
}) {
  const [file, setFile] = useState<File | null>(null);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [done, setDone] = useState<string | null>(null);
  const input = useRef<HTMLInputElement>(null);
  const id = useId();

  async function submit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    if (!file) return;
    if (file.size > MAX_MB * 1024 * 1024) {
      setError(`El archivo pesa ${formatBytes(file.size)}; el máximo es ${MAX_MB} MB.`);
      return;
    }
    const form = new FormData(event.currentTarget);
    setBusy(true);
    setError(null);
    setDone(null);
    try {
      await onUpload(file, form);
      setDone(`Se subió ${file.name}.`);
      setFile(null);
      event.currentTarget?.reset();
      if (input.current) input.current.value = "";
    } catch (err) {
      setError(errorMessage(err));
    } finally {
      setBusy(false);
    }
  }

  return (
    <form onSubmit={submit} className="panel space-y-3 p-4">
      <div className="flex flex-wrap items-end gap-3">
        <div className="min-w-0 flex-1 basis-60">
          <span className="label" id={`${id}-label`}>
            {label}
          </span>
          {/* El input nativo queda oculto (su texto sale en el idioma del navegador); la etiqueta
              hace de botón y el foco del teclado se dibuja en ella con peer-focus-visible. */}
          <input
            ref={input}
            id={`${id}-file`}
            type="file"
            accept={accept}
            disabled={busy}
            onChange={(e) => {
              setFile(e.target.files?.[0] ?? null);
              setError(null);
              setDone(null);
            }}
            aria-labelledby={`${id}-label`}
            aria-describedby={`${id}-hint`}
            className="peer sr-only"
          />
          <label
            htmlFor={`${id}-file`}
            className="field flex cursor-pointer items-center gap-3 p-1 text-sm peer-focus-visible:outline-2 peer-focus-visible:outline-cyan peer-disabled:cursor-not-allowed peer-disabled:opacity-60"
          >
            <span className="rounded bg-raised px-3 py-1 font-medium">Elegir archivo</span>
            <span className={`min-w-0 truncate ${file ? "text-text" : "text-muted"}`}>
              {file ? `${file.name} (${formatBytes(file.size)})` : "Ningún archivo elegido"}
            </span>
          </label>
        </div>
        {children}
        <button type="submit" className="btn btn-primary" disabled={!file || busy}>
          <Upload aria-hidden className="size-4" />
          {busy ? "Subiendo y procesando…" : "Subir"}
        </button>
      </div>
      <p id={`${id}-hint`} className="text-xs text-muted">
        {hint} Máximo {MAX_MB} MB.
      </p>
      <div aria-live="polite">
        {error && (
          <p role="alert" className="text-sm text-fail">
            {error}
          </p>
        )}
        {done && <p className="text-sm text-ok">{done}</p>}
      </div>
    </form>
  );
}
