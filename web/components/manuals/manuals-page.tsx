"use client";

import { BookOpen, FileText, RefreshCw, ScanText, Trash2 } from "lucide-react";
import Link from "next/link";
import { useState } from "react";

import { ConfirmDialog } from "@/components/ui/confirm-dialog";
import { DuotonePhoto } from "@/components/ui/photo";
import { Empty, ErrorNotice, Loading, PageHeader } from "@/components/ui/states";
import { uploadFile, UploadForm } from "@/components/ui/upload-form";
import { apiFetch, errorMessage, postJson } from "@/lib/api";
import { formatInt, formatUsd, plural } from "@/lib/format";
import { photoForManual } from "@/lib/labels";
import type { Manual, OcrResult } from "@/lib/types";
import { useApi } from "@/lib/use-api";

type Notice = { kind: "ok" | "fail"; text: string };

function ManualCard({ manual, onChanged }: { manual: Manual; onChanged: () => void }) {
  const [busy, setBusy] = useState<"ocr" | "index" | "delete" | null>(null);
  const [notice, setNotice] = useState<Notice | null>(null);
  const [confirming, setConfirming] = useState(false);

  async function act(kind: "ocr" | "index", run: () => Promise<string>) {
    setBusy(kind);
    setNotice(null);
    try {
      setNotice({ kind: "ok", text: await run() });
      onChanged();
    } catch (err) {
      setNotice({ kind: "fail", text: errorMessage(err) });
    } finally {
      setBusy(null);
    }
  }

  const ocr = () =>
    act("ocr", async () => {
      const r = await postJson<OcrResult>(`/v1/manuales/${manual.id}/ocr`, {});
      const parts = [`OCR de ${plural(r.paginas_procesadas.length, "página", "páginas")} por ${formatUsd(r.uso.costo_usd)}.`];
      if (r.paginas_pendientes) parts.push(`Faltan ${r.paginas_pendientes}: vuelve a correrlo.`);
      if (r.error) parts.push(r.error);
      return parts.join(" ");
    });

  const reindex = () =>
    act("index", async () => {
      const r = await postJson<{ fragmentos: number }>(`/v1/manuales/${manual.id}/reindexar`, {});
      return `Reindexado: ${formatInt(r.fragmentos)} fragmentos (sin costo).`;
    });

  async function remove() {
    setBusy("delete");
    try {
      await apiFetch<void>(`/v1/manuales/${manual.id}`, { method: "DELETE" });
      setConfirming(false);
      onChanged();
    } catch (err) {
      setConfirming(false);
      setNotice({ kind: "fail", text: errorMessage(err) });
      setBusy(null);
    }
  }

  return (
    <li className="panel flex flex-col overflow-hidden">
      <Link href={`/manuales/${manual.id}`} className="group block" aria-label={`Abrir ${manual.nombre_archivo}`}>
        <DuotonePhoto photo={photoForManual(manual.equipo_modelo, manual.nombre_archivo)} sizes="(min-width: 768px) 33vw, 100vw" className="aspect-[3/1]" decorative />
      </Link>
      <div className="flex flex-1 flex-col gap-2 p-4">
        <div className="flex items-start gap-2">
          <FileText aria-hidden className="mt-0.5 size-4 shrink-0 text-cyan" />
          <h2 className="min-w-0 flex-1 font-semibold leading-6 break-words">
            <Link href={`/manuales/${manual.id}`} className="hover:underline">
              {manual.nombre_archivo}
            </Link>
          </h2>
        </div>
        <div className="flex flex-wrap gap-1.5">
          {manual.equipo_modelo && <span className="plate font-mono">{manual.equipo_modelo}</span>}
          {manual.idioma && <span className="plate">{manual.idioma}</span>}
          <span className="plate">{plural(manual.num_paginas, "página", "páginas")}</span>
        </div>
        {manual.paginas_sin_texto > 0 ? (
          <p className="flex items-center gap-2 text-sm text-warn">
            <span className="led" data-state="warn" aria-hidden />
            {plural(manual.paginas_sin_texto, "página necesita", "páginas necesitan")} OCR
          </p>
        ) : (
          <p className="flex items-center gap-2 text-sm text-text-2">
            <span className="led" data-state="ok" aria-hidden />
            Todo el texto se puede buscar
          </p>
        )}
        <div aria-live="polite" className="text-sm">
          {notice && <p className={notice.kind === "ok" ? "text-ok" : "text-fail"}>{notice.text}</p>}
        </div>
        <div className="mt-auto flex flex-wrap gap-2 pt-1">
          <Link href={`/manuales/${manual.id}`} className="btn btn-outline">
            <BookOpen aria-hidden className="size-4" />
            Ver
          </Link>
          {manual.paginas_sin_texto > 0 && (
            <button type="button" className="btn btn-primary" onClick={ocr} disabled={busy !== null} title="Usa la visión de Claude: tiene costo">
              <ScanText aria-hidden className="size-4" />
              {busy === "ocr" ? "Leyendo páginas…" : "OCR con Claude"}
            </button>
          )}
          <button type="button" className="btn btn-ghost" onClick={reindex} disabled={busy !== null}>
            <RefreshCw aria-hidden className={`size-4 ${busy === "index" ? "motion-safe:animate-spin" : ""}`} />
            Reindexar
          </button>
          <button type="button" className="btn btn-ghost text-fail" onClick={() => setConfirming(true)} disabled={busy !== null} aria-label={`Borrar ${manual.nombre_archivo}`}>
            <Trash2 aria-hidden className="size-4" />
          </button>
        </div>
      </div>
      <ConfirmDialog
        open={confirming}
        title="¿Borrar este manual?"
        confirmLabel="Borrar manual"
        danger
        busy={busy === "delete"}
        onConfirm={remove}
        onCancel={() => setConfirming(false)}
      >
        Se borran <strong className="text-text">{manual.nombre_archivo}</strong>, sus páginas y sus fragmentos. El agente ya no podrá citarlo.
        Los manuales de ejemplo se vuelven a cargar al reiniciar la API.
      </ConfirmDialog>
    </li>
  );
}

export function ManualsPage() {
  const manuals = useApi<Manual[]>("/v1/manuales");

  return (
    <div className="mx-auto w-full max-w-6xl px-3 py-6 sm:px-5">
      <PageHeader title="Manuales" description="El agente busca en estos PDF y cita la página. Las páginas escaneadas necesitan OCR." />
      <div className="mb-6">
        <UploadForm
          accept="application/pdf,.pdf"
          label="Manual en PDF"
          hint="Se extrae el texto de cada página y se indexa para la búsqueda (sin costo). Las páginas sin texto quedan marcadas para OCR."
          onUpload={async (file, form) => {
            await uploadFile<Manual>("/v1/manuales", file, {
              equipo_modelo: String(form.get("equipo_modelo") ?? "").trim(),
              idioma: String(form.get("idioma") ?? "").trim(),
            });
            manuals.reload();
          }}
        >
          <div className="w-32">
            <label htmlFor="equipo_modelo" className="label">
              Modelo (opcional)
            </label>
            <input id="equipo_modelo" name="equipo_modelo" className="field font-mono" placeholder="HX-90" maxLength={50} />
          </div>
          <div className="w-24">
            <label htmlFor="idioma" className="label">
              Idioma
            </label>
            <input id="idioma" name="idioma" className="field" placeholder="es" maxLength={10} />
          </div>
        </UploadForm>
      </div>
      {manuals.loading && !manuals.data && <Loading />}
      {manuals.error && <ErrorNotice message={manuals.error} onRetry={manuals.reload} />}
      {manuals.data?.length === 0 && (
        <Empty title="No hay manuales" icon={<BookOpen className="size-6" aria-hidden />}>
          Sube un PDF. Los manuales de ejemplo se cargan solos al arrancar la API.
        </Empty>
      )}
      {manuals.data && manuals.data.length > 0 && (
        <ul className="grid gap-4 md:grid-cols-2 xl:grid-cols-3">
          {manuals.data.map((m) => (
            <ManualCard key={m.id} manual={m} onChanged={manuals.reload} />
          ))}
        </ul>
      )}
    </div>
  );
}
