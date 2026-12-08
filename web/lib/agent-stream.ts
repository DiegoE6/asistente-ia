// Llama al agente (v1 o v2) y entrega los eventos ya parseados.

import { API_BASE, errorFromResponse } from "./api";
import { readSse, type RawEvent } from "./sse";
import type { AgentEvent, AgentEventName } from "./types";

const KNOWN_EVENTS = new Set<AgentEventName>([
  "herramienta",
  "resultado",
  "sql",
  "borrador",
  "riesgo",
  "filtro_manual",
  "texto",
  "citas",
  "uso",
  "error",
  "nodo",
  "ruta",
  "aprobacion_requerida",
  "revision",
]);

export const INTERRUPTED: AgentEvent = {
  event: "error",
  data: { codigo: "conexion_interrumpida", mensaje: "Se interrumpió la conexión con la API antes de terminar." },
};

/** Convierte un evento crudo en uno del agente. Los nombres desconocidos se ignoran (null) y el
 *  JSON roto se vuelve un evento `error` para que el turno no se quede colgado. */
export function toAgentEvent(raw: RawEvent): AgentEvent | null {
  if (!KNOWN_EVENTS.has(raw.event as AgentEventName)) return null;
  try {
    return { event: raw.event, data: JSON.parse(raw.data) } as AgentEvent;
  } catch {
    return {
      event: "error",
      data: { codigo: "evento_invalido", mensaje: `La API mandó un evento "${raw.event}" que no se pudo leer.` },
    };
  }
}

/** Itera los eventos de un body. Si el stream se corta sin el evento final `uso` (ni un
 *  `error`), agrega un error de conexión interrumpida. */
export async function* agentEvents(body: ReadableStream<Uint8Array>): AsyncGenerator<AgentEvent> {
  let finished = false;
  for await (const raw of readSse(body)) {
    const event = toAgentEvent(raw);
    if (!event) continue;
    if (event.event === "uso" || event.event === "error") finished = true;
    yield event;
  }
  if (!finished) yield INTERRUPTED;
}

export interface AskBody {
  mensaje: string;
  conversacion_id?: string | null;
  fuente_id?: string | null;
}

export interface ResumeBody {
  aprobado: boolean;
  resuelto_por: string;
  comentario?: string | null;
}

/** POST que responde SSE. Un status que no sea 2xx (409, 503...) lanza ApiError antes del stream. */
export async function postStream(
  path: string,
  body: AskBody | ResumeBody,
  signal?: AbortSignal,
): Promise<AsyncGenerator<AgentEvent>> {
  const response = await fetch(`${API_BASE}${path}`, {
    method: "POST",
    headers: { "Content-Type": "application/json", Accept: "text/event-stream" },
    body: JSON.stringify(body),
    signal,
  });
  if (!response.ok || !response.body) throw await errorFromResponse(response);
  return agentEvents(response.body);
}

export function askPath(version: "v1" | "v2"): string {
  return version === "v1" ? "/v1/agente" : "/v2/agente";
}

export function resumePath(conversationId: string): string {
  return `/v2/agente/${conversationId}/reanudar`;
}
