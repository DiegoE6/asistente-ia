"use client";

import { Plus } from "lucide-react";
import { useCallback, useEffect, useState } from "react";

import { ErrorNotice } from "@/components/ui/states";
import { apiFetch, errorMessage } from "@/lib/api";
import { formatRelative } from "@/lib/format";
import type { ConversationSummary } from "@/lib/types";

const PAGE = 30;

export function ConversationList({
  activeId,
  refreshKey,
  onOpen,
  onNew,
}: {
  activeId: string | null;
  /** Cambia cuando termina un turno, para refrescar la lista. */
  refreshKey: string;
  onOpen: (id: string) => void;
  onNew: () => void;
}) {
  const [items, setItems] = useState<ConversationSummary[]>([]);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);
  const [hasMore, setHasMore] = useState(false);

  const fetchPage = useCallback(
    (offset: number) => apiFetch<ConversationSummary[]>(`/v1/conversaciones?limite=${PAGE}&desde=${offset}`),
    [],
  );

  useEffect(() => {
    let active = true;
    fetchPage(0)
      .then((page) => {
        if (!active) return;
        setItems(page);
        setHasMore(page.length === PAGE);
        setError(null);
      })
      .catch((err) => active && setError(errorMessage(err)))
      .finally(() => active && setLoading(false));
    return () => {
      active = false;
    };
  }, [fetchPage, refreshKey]);

  async function more() {
    try {
      const page = await fetchPage(items.length);
      setHasMore(page.length === PAGE);
      setItems((prev) => [...prev, ...page.filter((p) => !prev.some((i) => i.id === p.id))]);
    } catch (err) {
      setError(errorMessage(err));
    }
  }

  return (
    <div className="flex h-full min-h-0 flex-col">
      <div className="p-3">
        <button type="button" onClick={onNew} className="btn btn-outline w-full justify-start">
          <Plus aria-hidden className="size-4" />
          Nueva conversación
        </button>
      </div>
      <h2 className="px-4 pb-1 text-xs font-medium text-muted">Conversaciones</h2>
      <div className="min-h-0 flex-1 overflow-y-auto px-2 pb-3">
        {loading && <p className="px-2 py-2 text-sm text-muted">Cargando…</p>}
        {error && (
          <div className="px-1">
            <ErrorNotice message={error} />
          </div>
        )}
        {!loading && !error && items.length === 0 && <p className="px-2 py-2 text-sm text-muted">Aún no hay conversaciones.</p>}
        <ul className="space-y-0.5">
          {items.map((item) => {
            const active = item.id === activeId;
            return (
              <li key={item.id}>
                <button
                  type="button"
                  onClick={() => onOpen(item.id)}
                  aria-current={active ? "true" : undefined}
                  className={`relative w-full rounded-md px-2.5 py-2 text-left transition-colors ${
                    active ? "bg-raised text-text" : "text-text-2 hover:bg-raised/60 hover:text-text"
                  }`}
                >
                  {active && <span aria-hidden className="absolute inset-y-2 left-0 w-0.5 rounded-full bg-amber" />}
                  <span className="line-clamp-2 text-sm leading-5">{item.primera_pregunta || "(sin pregunta)"}</span>
                  <span className="mt-0.5 flex items-center gap-2 font-mono text-xs text-muted">
                    <span className="rounded border border-line px-1">{item.version}</span>
                    {formatRelative(item.actualizado_en)}
                  </span>
                </button>
              </li>
            );
          })}
        </ul>
        {hasMore && (
          <button type="button" onClick={more} className="btn btn-ghost mt-2 w-full text-xs">
            Cargar más
          </button>
        )}
      </div>
    </div>
  );
}
