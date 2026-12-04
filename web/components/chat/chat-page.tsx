"use client";

import { Menu, X } from "lucide-react";
import { usePathname, useRouter, useSearchParams } from "next/navigation";
import { useCallback, useEffect, useRef, useState } from "react";

import { ErrorNotice } from "@/components/ui/states";
import { errorMessage } from "@/lib/api";
import { isBusy, pendingTurn } from "@/lib/chat-reducer";
import type { Citation, Source, Version } from "@/lib/types";
import { useApi } from "@/lib/use-api";

import { CitationDrawer } from "./citation-drawer";
import { Composer } from "./composer";
import { ConversationList } from "./conversation-list";
import { EmptyState } from "./empty-state";
import { TurnView } from "./turn-view";
import { useChat } from "./use-chat";

const VERSIONS: { value: Version; label: string; hint: string }[] = [
  { value: "v1", label: "v1", hint: "Un agente con herramientas" },
  { value: "v2", label: "v2", hint: "Multi-agente con aprobación" },
];

export function ChatPage() {
  const params = useSearchParams();
  const router = useRouter();
  const pathname = usePathname();
  const urlId = params.get("c");
  const { state, dispatch, send, resolve, stop, load } = useChat("v2");
  const sources = useApi<Source[]>("/v1/fuentes");
  const [citation, setCitation] = useState<Citation | null>(null);
  const [menuOpen, setMenuOpen] = useState(false);
  const [loadError, setLoadError] = useState<string | null>(null);
  const scroller = useRef<HTMLDivElement>(null);
  const stickToBottom = useRef(true);
  const busy = isBusy(state);
  const waiting = pendingTurn(state);

  // Base por defecto: la de ejemplo (o la primera) cuando todavía no hay conversación.
  const defaultSource = sources.data?.find((s) => s.tipo === "ejemplo")?.id ?? sources.data?.[0]?.id ?? null;
  const sourceId = state.sourceId ?? (state.conversationId ? null : defaultSource);

  // La URL (?c=id) manda: abrir una conversación del historial o empezar de cero.
  useEffect(() => {
    if (busy) return;
    if (urlId && urlId !== state.conversationId) {
      load(urlId)
        .then(() => setLoadError(null))
        .catch((err) => setLoadError(errorMessage(err)));
    } else if (!urlId && state.conversationId) {
      dispatch({ type: "reset" });
    }
    // Solo cuando cambia la URL; el resto se lee al momento.
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [urlId]);

  // Conversación nueva: en cuanto la API da su id, se pone en la URL (sin recargar la página).
  useEffect(() => {
    if (state.conversationId && state.conversationId !== urlId) {
      router.replace(`${pathname}?c=${state.conversationId}`, { scroll: false });
    }
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [state.conversationId]);

  // Al terminar un turno cambia esta clave y la lista de conversaciones se vuelve a pedir.
  const refreshKey = `${state.conversationId}:${state.turns.filter((t) => t.status !== "streaming").length}`;

  // Sigue el final mientras llega texto, salvo que la persona haya subido a leer.
  useEffect(() => {
    const el = scroller.current;
    if (el && stickToBottom.current && state.turns.length > 0) el.scrollTop = el.scrollHeight;
  }, [state.turns]);

  const onScroll = useCallback(() => {
    const el = scroller.current;
    if (el) stickToBottom.current = el.scrollHeight - el.scrollTop - el.clientHeight < 80;
  }, []);

  const ask = useCallback(
    (question: string) => {
      stickToBottom.current = true;
      if (!state.sourceId && sourceId) dispatch({ type: "set_source", sourceId });
      void send(question);
    },
    [dispatch, send, sourceId, state.sourceId],
  );

  const openConversation = useCallback(
    (id: string) => {
      setMenuOpen(false);
      router.push(`${pathname}?c=${id}`, { scroll: false });
    },
    [pathname, router],
  );

  const newConversation = useCallback(() => {
    setMenuOpen(false);
    stop();
    dispatch({ type: "reset" });
    setLoadError(null);
    router.push(pathname, { scroll: false });
  }, [dispatch, pathname, router, stop]);

  const closeCitation = useCallback(() => setCitation(null), []);
  const started = state.turns.length > 0;
  const sourceName = sources.data?.find((s) => s.id === sourceId)?.nombre;

  return (
    <div className="flex min-h-0 min-w-0 flex-1">
      {/* Conversaciones: columna fija en escritorio, panel deslizable en móvil. */}
      <div
        aria-hidden
        data-state={menuOpen ? "open" : "closed"}
        onClick={() => setMenuOpen(false)}
        className="scrim fixed inset-0 z-40 bg-black/50 lg:hidden"
      />
      <aside
        aria-label="Conversaciones"
        className={`drawer fixed inset-y-0 left-0 z-50 w-72 border-r border-line bg-panel lg:sticky lg:top-14 lg:z-0 lg:h-[calc(100dvh-3.5rem)] lg:translate-x-0 lg:transition-none ${
          menuOpen ? "translate-x-0" : "max-lg:invisible max-lg:-translate-x-full"
        }`}
      >
        <div className="flex items-center justify-end p-2 lg:hidden">
          <button type="button" onClick={() => setMenuOpen(false)} className="btn btn-ghost size-9 min-h-0 p-0" aria-label="Cerrar conversaciones">
            <X aria-hidden className="size-4" />
          </button>
        </div>
        <ConversationList activeId={state.conversationId} refreshKey={refreshKey} onOpen={openConversation} onNew={newConversation} />
      </aside>

      <section className="flex min-w-0 flex-1 flex-col" aria-label="Chat">
        <div className="flex flex-wrap items-center gap-2 border-b border-line bg-bg/80 px-3 py-2 sm:px-5">
          <button
            type="button"
            onClick={() => setMenuOpen(true)}
            className="btn btn-ghost size-9 min-h-0 p-0 lg:hidden"
            aria-label="Abrir conversaciones"
            aria-expanded={menuOpen}
          >
            <Menu aria-hidden className="size-4" />
          </button>

          <fieldset className="flex rounded-md border border-line bg-inset p-0.5" disabled={started}>
            <legend className="sr-only">Versión del agente</legend>
            {VERSIONS.map((v) => (
              <label
                key={v.value}
                title={v.hint}
                className={`relative cursor-pointer rounded px-2.5 py-1 font-mono text-xs transition-colors has-[:focus-visible]:outline-2 has-[:focus-visible]:outline-cyan ${
                  state.version === v.value ? "bg-raised text-text shadow-sm" : "text-text-2 hover:text-text"
                } ${started ? "cursor-not-allowed" : ""}`}
              >
                <input
                  type="radio"
                  name="version"
                  value={v.value}
                  checked={state.version === v.value}
                  onChange={() => dispatch({ type: "set_version", version: v.value })}
                  className="sr-only"
                />
                {v.label}
                <span className="sr-only">: {v.hint}</span>
              </label>
            ))}
          </fieldset>

          <label htmlFor="fuente" className="sr-only">
            Base de historial
          </label>
          <select
            id="fuente"
            className="field h-8 min-h-0 w-auto max-w-[14rem] py-0 text-sm sm:max-w-xs"
            value={sourceId ?? ""}
            disabled={started || !sources.data}
            onChange={(e) => dispatch({ type: "set_source", sourceId: e.target.value || null })}
          >
            {!sources.data && <option value="">{sources.error ? "Sin bases" : "Cargando bases…"}</option>}
            {state.conversationId && !sourceId && <option value="">Base de la conversación</option>}
            {sources.data?.map((s) => (
              <option key={s.id} value={s.id}>
                {s.nombre}
              </option>
            ))}
          </select>
          {started && (
            <span className="text-xs text-muted max-sm:hidden">Para cambiar versión o base, empieza una conversación nueva.</span>
          )}
        </div>

        <div ref={scroller} onScroll={onScroll} className="min-h-0 flex-1 overflow-y-auto px-3 sm:px-5">
          {loadError && (
            <div className="mx-auto max-w-3xl pt-4">
              <ErrorNotice title="No se pudo abrir la conversación" message={loadError} />
            </div>
          )}
          {!started && !loadError && <EmptyState onPick={ask} disabled={busy} />}
          {started && (
            <div className="mx-auto max-w-3xl space-y-8 py-6" aria-live="polite" aria-busy={busy}>
              {state.turns.map((turn, i) => (
                <TurnView
                  key={turn.id}
                  turn={turn}
                  sourceId={sourceId}
                  conversationId={state.conversationId}
                  onCite={setCitation}
                  onResolve={(turnId, decision) => resolve(turnId, decision)}
                  isLast={i === state.turns.length - 1}
                />
              ))}
            </div>
          )}
        </div>

        <div className="mx-auto w-full max-w-3xl px-3 pb-3 sm:px-5 sm:pb-4">
          <Composer
            busy={busy}
            blockedReason={waiting ? "Aprueba o rechaza la orden propuesta para seguir." : undefined}
            onSend={ask}
            onStop={stop}
          />
          <p className="mt-1.5 truncate text-center text-xs text-muted">
            {state.version === "v2" ? "Multi-agente v2" : "Agente v1"}
            {sourceName ? ` sobre ${sourceName}` : ""}. Revisa las fuentes antes de actuar.
          </p>
        </div>
      </section>

      <CitationDrawer citation={citation} onClose={closeCitation} />
    </div>
  );
}
