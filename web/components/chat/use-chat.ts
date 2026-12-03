"use client";

import { useCallback, useEffect, useReducer, useRef } from "react";

import { askPath, postStream, resumePath, type ResumeBody } from "@/lib/agent-stream";
import { apiFetch, ApiError, errorMessage } from "@/lib/api";
import { chatReducer, initialChat, type ChatState } from "@/lib/chat-reducer";
import type { AgentEvent, PendingApproval, StoredTurn, Version } from "@/lib/types";

interface ConversationInfo {
  id: string;
  fuente_id: string | null;
  prompt_version: string;
}

const GRAPH_PROMPT = "multiagente_v1";

/** Estado del chat + acciones. El texto que llega token por token se junta y se aplica una vez
 *  por cuadro (requestAnimationFrame): decenas de eventos por segundo no causan decenas de renders. */
export function useChat(initialVersion: Version = "v2") {
  const [state, dispatch] = useReducer(chatReducer, initialVersion, (v) => initialChat(v));
  // useRef guarda un valor que sobrevive entre renders sin volver a renderizar: aquí, la versión
  // más reciente del estado para usarla dentro de funciones asíncronas.
  const stateRef = useRef<ChatState>(state);
  const controller = useRef<AbortController | null>(null);

  useEffect(() => {
    stateRef.current = state;
  }, [state]);

  const consume = useCallback(async (turnId: string, events: AsyncGenerator<AgentEvent>) => {
    let pending = "";
    let frame: number | null = null;
    const flush = () => {
      if (frame !== null) cancelAnimationFrame(frame);
      frame = null;
      if (!pending) return;
      dispatch({ type: "event", turnId, event: { event: "texto", data: { texto: pending } }, now: Date.now() });
      pending = "";
    };
    try {
      for await (const event of events) {
        if (event.event === "texto" && !event.data.texto.startsWith("\n\n⚠️")) {
          pending += event.data.texto;
          frame ??= requestAnimationFrame(flush);
          continue;
        }
        flush();
        dispatch({ type: "event", turnId, event, now: Date.now() });
      }
    } finally {
      flush();
    }
  }, []);

  const run = useCallback(
    async (turnId: string, start: (signal: AbortSignal) => Promise<AsyncGenerator<AgentEvent>>, onFail?: () => void) => {
      const abort = new AbortController();
      controller.current = abort;
      try {
        await consume(turnId, await start(abort.signal));
      } catch (error) {
        if (abort.signal.aborted) {
          dispatch({ type: "fail", turnId, code: "cancelado", message: "Detuviste la respuesta.", now: Date.now() });
        } else if (onFail && error instanceof ApiError) {
          onFail();
          throw error;
        } else {
          const code = error instanceof ApiError ? `http_${error.status}` : "sin_conexion";
          dispatch({ type: "fail", turnId, code, message: errorMessage(error), now: Date.now() });
        }
      } finally {
        if (controller.current === abort) controller.current = null;
      }
    },
    [consume],
  );

  const send = useCallback(
    async (question: string) => {
      const current = stateRef.current;
      const id = crypto.randomUUID();
      dispatch({ type: "ask", id, question, now: Date.now(), askedAt: new Date().toISOString() });
      await run(id, (signal) =>
        postStream(
          askPath(current.version),
          { mensaje: question, conversacion_id: current.conversationId, fuente_id: current.sourceId },
          signal,
        ),
      );
    },
    [run],
  );

  /** Aprobar o rechazar la orden pausada. Si /reanudar falla antes del stream (409, 503), la
   *  tarjeta vuelve a quedar pendiente y el error se lanza para mostrarlo en ella. */
  const resolve = useCallback(
    async (turnId: string, body: ResumeBody) => {
      const conversationId = stateRef.current.conversationId;
      if (!conversationId) throw new Error("No hay conversación activa.");
      dispatch({ type: "resume", turnId, now: Date.now() });
      await run(
        turnId,
        (signal) => postStream(resumePath(conversationId), body, signal),
        () => dispatch({ type: "approval_failed", turnId }),
      );
    },
    [run],
  );

  const stop = useCallback(() => controller.current?.abort(), []);

  const load = useCallback(async (conversationId: string) => {
    controller.current?.abort();
    const [info, turns] = await Promise.all([
      apiFetch<ConversationInfo>(`/v1/conversaciones/${conversationId}`),
      apiFetch<StoredTurn[]>(`/v1/conversaciones/${conversationId}/turnos`),
    ]);
    const version: Version = info.prompt_version === GRAPH_PROMPT ? "v2" : "v1";
    dispatch({ type: "load", conversationId, version, sourceId: info.fuente_id, turns });
    if (version === "v2" && turns.at(-1)?.respuesta === null) {
      // Turno pausado esperando aprobación: la propuesta vive en el checkpoint del grafo.
      const pending = await apiFetch<PendingApproval[]>(`/v2/agente/pendientes?conversacion_id=${conversationId}`);
      if (pending[0]) dispatch({ type: "attach_proposal", proposal: pending[0].propuesta });
    }
  }, []);

  return { state, dispatch, send, resolve, stop, load };
}
