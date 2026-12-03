"use client";

import { ArrowLeft, ChevronLeft, ChevronRight } from "lucide-react";
import Link from "next/link";
import { useParams, usePathname, useRouter, useSearchParams } from "next/navigation";
import { useState } from "react";

import { ErrorNotice, Loading } from "@/components/ui/states";
import { manualPageImageUrl } from "@/lib/api";
import type { Manual, ManualPage } from "@/lib/types";
import { useApi } from "@/lib/use-api";

export function ManualViewer() {
  const { id } = useParams<{ id: string }>();
  const params = useSearchParams();
  const router = useRouter();
  const pathname = usePathname();
  const manuals = useApi<Manual[]>("/v1/manuales");
  const manual = manuals.data?.find((m) => m.id === id);
  const total = manual?.num_paginas ?? 1;
  const requested = Number(params.get("pagina") ?? "1");
  const pageNumber = Number.isInteger(requested) && requested >= 1 ? Math.min(requested, total) : 1;
  const page = useApi<ManualPage>(manual ? `/v1/manuales/${id}/paginas/${pageNumber}` : null);
  const [draft, setDraft] = useState<string | null>(null);

  function go(n: number) {
    setDraft(null);
    router.replace(`${pathname}?pagina=${Math.max(1, Math.min(total, n))}`, { scroll: false });
  }

  if (manuals.loading && !manuals.data) {
    return (
      <div className="mx-auto max-w-6xl px-3 py-6 sm:px-5">
        <Loading label="Cargando manual…" />
      </div>
    );
  }
  if (manuals.error) {
    return (
      <div className="mx-auto max-w-6xl px-3 py-6 sm:px-5">
        <ErrorNotice message={manuals.error} onRetry={manuals.reload} />
      </div>
    );
  }
  if (!manual) {
    return (
      <div className="mx-auto max-w-6xl px-3 py-6 sm:px-5">
        <ErrorNotice title="No existe ese manual" message="Puede que lo hayan borrado." />
        <Link href="/manuales" className="btn btn-outline mt-4">
          <ArrowLeft aria-hidden className="size-4" />
          Volver a manuales
        </Link>
      </div>
    );
  }

  return (
    <div className="mx-auto w-full max-w-6xl px-3 py-6 sm:px-5">
      <div className="mb-4 flex flex-wrap items-center gap-3">
        <Link href="/manuales" className="btn btn-ghost size-9 min-h-0 p-0" aria-label="Volver a manuales">
          <ArrowLeft aria-hidden className="size-4" />
        </Link>
        <div className="min-w-0 flex-1">
          <h1 className="truncate text-xl font-semibold">{manual.nombre_archivo}</h1>
          <p className="flex flex-wrap gap-1.5 pt-0.5">
            {manual.equipo_modelo && <span className="plate font-mono">{manual.equipo_modelo}</span>}
            {manual.idioma && <span className="plate">{manual.idioma}</span>}
          </p>
        </div>
        <nav aria-label="Páginas" className="flex items-center gap-1">
          <button type="button" className="btn btn-outline size-9 min-h-0 p-0" onClick={() => go(pageNumber - 1)} disabled={pageNumber <= 1} aria-label="Página anterior">
            <ChevronLeft aria-hidden className="size-4" />
          </button>
          <form
            onSubmit={(e) => {
              e.preventDefault();
              go(Number(draft ?? pageNumber));
            }}
            className="flex items-center gap-1.5 font-mono text-sm"
          >
            <label htmlFor="pagina" className="sr-only">
              Página
            </label>
            <input
              id="pagina"
              inputMode="numeric"
              className="field h-9 w-14 text-center"
              value={draft ?? String(pageNumber)}
              onChange={(e) => setDraft(e.target.value.replace(/\D/g, ""))}
              onBlur={() => draft && go(Number(draft))}
            />
            <span className="text-text-2">de {total}</span>
          </form>
          <button type="button" className="btn btn-outline size-9 min-h-0 p-0" onClick={() => go(pageNumber + 1)} disabled={pageNumber >= total} aria-label="Página siguiente">
            <ChevronRight aria-hidden className="size-4" />
          </button>
        </nav>
      </div>

      <div className="grid gap-4 lg:grid-cols-2">
        <figure className="panel p-2">
          {/* La API renderiza la página a PNG y la guarda en caché de disco. */}
          {/* eslint-disable-next-line @next/next/no-img-element */}
          <img
            key={pageNumber}
            src={manualPageImageUrl(manual.id, pageNumber)}
            alt={`Página ${pageNumber} de ${manual.nombre_archivo}`}
            className="aspect-[8.5/11] w-full rounded bg-white object-contain"
          />
        </figure>
        <section className="panel flex min-h-0 flex-col p-4" aria-label={`Texto de la página ${pageNumber}`}>
          <div className="mb-3 flex flex-wrap items-center gap-2">
            <h2 className="font-semibold">Texto extraído</h2>
            {page.data && (
              <span className="plate">{page.data.origen_texto === "ocr" ? "Transcrito con OCR (Claude)" : "Texto del PDF"}</span>
            )}
          </div>
          {page.loading && !page.data && <Loading rows={2} />}
          {page.error && <ErrorNotice message={page.error} onRetry={page.reload} />}
          {page.data?.requiere_ocr && (
            <p className="mb-3 flex items-center gap-2 text-sm text-warn">
              <span className="led" data-state="warn" aria-hidden />
              Esta página casi no tiene texto: córrele OCR desde la lista de manuales.
            </p>
          )}
          {page.data && (
            <pre className="max-h-[70vh] flex-1 overflow-auto font-sans text-sm leading-6 whitespace-pre-wrap text-text">
              {page.data.texto || "(sin texto)"}
            </pre>
          )}
        </section>
      </div>
    </div>
  );
}
