"use client";

import { Database, Lock, Table2, Trash2 } from "lucide-react";
import Link from "next/link";
import { useState } from "react";

import { ConfirmDialog } from "@/components/ui/confirm-dialog";
import { Empty, ErrorNotice, Loading, PageHeader } from "@/components/ui/states";
import { uploadFile, UploadForm } from "@/components/ui/upload-form";
import { apiFetch, errorMessage } from "@/lib/api";
import { formatBytes, formatDateTime, plural } from "@/lib/format";
import type { Source } from "@/lib/types";
import { useApi } from "@/lib/use-api";

const FORMAT_LABELS = { sqlite: "SQLite", csv: "CSV", xlsx: "Excel" } as const;

function SourceRow({ source, onDeleted }: { source: Source; onDeleted: () => void }) {
  const [confirming, setConfirming] = useState(false);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const example = source.tipo === "ejemplo";

  async function remove() {
    setBusy(true);
    try {
      await apiFetch<void>(`/v1/fuentes/${source.id}`, { method: "DELETE" });
      setConfirming(false);
      onDeleted();
    } catch (err) {
      setError(errorMessage(err));
      setConfirming(false);
    } finally {
      setBusy(false);
    }
  }

  return (
    <li className="panel flex flex-wrap items-center gap-x-4 gap-y-2 p-4">
      <Database aria-hidden className="size-5 shrink-0 text-cyan" />
      <div className="min-w-0 flex-1 basis-56">
        <h2 className="font-semibold break-words">
          <Link href={`/fuentes/${source.id}`} className="hover:underline">
            {source.nombre}
          </Link>
        </h2>
        <p className="mt-1 flex flex-wrap gap-1.5">
          <span className="plate">{example ? "Ejemplo" : "Subida"}</span>
          <span className="plate">{FORMAT_LABELS[source.formato_original]}</span>
          <span className="plate font-mono">{formatBytes(source.tamano_bytes)}</span>
          <span className="plate">{plural(source.num_tablas, "tabla", "tablas")}</span>
        </p>
      </div>
      <p className="font-mono text-xs text-muted">{formatDateTime(source.creado_en)}</p>
      <div className="flex gap-2">
        <Link href={`/fuentes/${source.id}`} className="btn btn-outline">
          <Table2 aria-hidden className="size-4" />
          Esquema
        </Link>
        {example ? (
          <span className="btn btn-ghost cursor-default text-muted" title="La planta de ejemplo no se puede borrar">
            <Lock aria-hidden className="size-4" />
            <span className="sr-only">La planta de ejemplo no se puede borrar</span>
          </span>
        ) : (
          <button type="button" className="btn btn-danger" onClick={() => setConfirming(true)} aria-label={`Borrar ${source.nombre}`}>
            <Trash2 aria-hidden className="size-4" />
          </button>
        )}
      </div>
      {error && (
        <p role="alert" className="w-full text-sm text-fail">
          {error}
        </p>
      )}
      <ConfirmDialog
        open={confirming}
        title="¿Borrar esta base?"
        confirmLabel="Borrar base"
        danger
        busy={busy}
        onConfirm={remove}
        onCancel={() => setConfirming(false)}
      >
        Se borra <strong className="text-text">{source.nombre}</strong> y su archivo. Las conversaciones que la usaban ya no podrán
        consultarla.
      </ConfirmDialog>
    </li>
  );
}

export function SourcesPage() {
  const sources = useApi<Source[]>("/v1/fuentes");
  return (
    <div className="mx-auto w-full max-w-5xl px-3 py-6 sm:px-5">
      <PageHeader title="Fuentes de datos" description="El historial de la planta que consulta el agente, siempre en solo lectura." />
      <div className="mb-6">
        <UploadForm
          accept=".sqlite,.db,.csv,.xlsx"
          label="Base de historial"
          hint="SQLite (.sqlite, .db), CSV o Excel (.xlsx). Se guarda como SQLite y el agente solo la lee."
          onUpload={async (file) => {
            await uploadFile<Source>("/v1/fuentes", file);
            sources.reload();
          }}
        />
      </div>
      {sources.loading && !sources.data && <Loading />}
      {sources.error && <ErrorNotice message={sources.error} onRetry={sources.reload} />}
      {sources.data?.length === 0 && <Empty title="No hay bases" icon={<Database className="size-6" aria-hidden />} />}
      <ul className="space-y-3">
        {sources.data?.map((s) => (
          <SourceRow key={s.id} source={s} onDeleted={sources.reload} />
        ))}
      </ul>
    </div>
  );
}
