"use client";

import { BookOpen, X } from "lucide-react";
import Link from "next/link";
import { useEffect, useRef, useState, useSyncExternalStore } from "react";
import ReactMarkdown from "react-markdown";
import remarkGfm from "remark-gfm";

import { manualPageImageUrl } from "@/lib/api";
import type { Citation } from "@/lib/types";

const DESKTOP = "(min-width: 1024px)";

/** Los fragmentos de los manuales vienen en Markdown (con tablas); dentro de las celdas traen
 *  <br>, que react-markdown no interpreta como HTML, así que se cambian por espacios. */
function quoteMarkdown(text: string): string {
  return text.replace(/<br\s*\/?>/gi, " ");
}

function subscribe(onChange: () => void) {
  const query = window.matchMedia(DESKTOP);
  query.addEventListener("change", onChange);
  return () => query.removeEventListener("change", onChange);
}

/** Panel de la cita: a la derecha en escritorio, hoja desde abajo en móvil. Siempre montado para que
 *  la transición de entrada y salida funcione; `inert` lo saca del foco cuando está cerrado. */
export function CitationDrawer({ citation, onClose }: { citation: Citation | null; onClose: () => void }) {
  const desktop = useSyncExternalStore(subscribe, () => window.matchMedia(DESKTOP).matches, () => true);
  const open = citation !== null;
  // La última cita se conserva mientras el panel se cierra, para que no se vacíe a media animación.
  const [shown, setShown] = useState<Citation | null>(citation);
  if (citation && citation !== shown) setShown(citation);
  const closeButton = useRef<HTMLButtonElement>(null);
  const opener = useRef<Element | null>(null);

  useEffect(() => {
    if (!open) return;
    opener.current = document.activeElement;
    closeButton.current?.focus();
    function onKey(event: KeyboardEvent) {
      if (event.key === "Escape") onClose();
    }
    document.addEventListener("keydown", onKey);
    return () => {
      document.removeEventListener("keydown", onKey);
      // Al cerrar, el foco regresa al botón de la cita que abrió el panel.
      if (opener.current instanceof HTMLElement) opener.current.focus();
    };
  }, [open, onClose]);

  const state = open ? "open" : "closed";
  const c = shown;

  return (
    <>
      <div
        aria-hidden
        data-state={state}
        onClick={onClose}
        className="scrim fixed inset-0 z-40 bg-black/50 lg:bg-black/25"
      />
      <aside
        role="dialog"
        aria-modal="true"
        aria-labelledby="cita-titulo"
        inert={!open}
        data-state={state}
        data-side={desktop ? "right" : "bottom"}
        className="drawer panel fixed z-50 flex flex-col shadow-[var(--shadow)] max-lg:inset-x-0 max-lg:bottom-0 max-lg:max-h-[85dvh] max-lg:rounded-b-none lg:top-0 lg:right-0 lg:h-dvh lg:w-[30rem] lg:rounded-r-none"
      >
        {c && (
          <>
            <div className="flex items-start gap-3 border-b border-line p-4">
              <span className="grid size-8 shrink-0 place-items-center rounded border border-cyan/50 bg-cyan/10 font-mono text-sm text-cyan">
                {c.numero}
              </span>
              <div className="min-w-0 flex-1">
                <h2 id="cita-titulo" className="truncate font-semibold">
                  {c.manual}
                </h2>
                <p className="text-sm text-text-2">
                  Página <span className="font-mono">{c.pagina}</span>
                  {c.seccion && <> en {c.seccion}</>}
                </p>
              </div>
              <button ref={closeButton} type="button" onClick={onClose} className="btn btn-ghost size-9 min-h-0 p-0" aria-label="Cerrar cita">
                <X aria-hidden className="size-4" />
              </button>
            </div>
            <div className="flex-1 space-y-4 overflow-y-auto p-4">
              <blockquote className="prose-answer prose-quote border-l-2 border-cyan pl-3 text-sm leading-6">
                <ReactMarkdown remarkPlugins={[remarkGfm]}>{quoteMarkdown(c.texto_citado)}</ReactMarkdown>
              </blockquote>
              <figure className="space-y-1">
                {/* La página renderizada por la API (PNG en caché de disco); su tamaño varía por manual. */}
                {/* eslint-disable-next-line @next/next/no-img-element */}
                <img
                  key={`${c.manual_id}-${c.pagina}`}
                  src={manualPageImageUrl(c.manual_id, c.pagina)}
                  alt={`Página ${c.pagina} de ${c.manual}`}
                  loading="lazy"
                  className="aspect-[8.5/11] w-full rounded border border-line bg-white object-contain"
                />
                <figcaption className="text-xs text-muted">Página {c.pagina} tal como aparece en el PDF.</figcaption>
              </figure>
              <Link href={`/manuales/${c.manual_id}?pagina=${c.pagina}`} className="btn btn-outline w-full" onClick={onClose}>
                <BookOpen aria-hidden className="size-4" />
                Abrir el manual en esta página
              </Link>
            </div>
          </>
        )}
      </aside>
    </>
  );
}
