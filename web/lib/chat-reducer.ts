// Estado del chat: los turnos de la conversación y cómo cambia cada uno con los eventos del agente.
// Es una función pura (estado + acción → estado nuevo) para poder probarla sin navegador.

import type {
  AgentEvent,
  Citation,
  DraftOrder,
  NodeUsage,
  Proposal,
  Review,
  RiskEstimate,
  StopReason,
  StoredTurn,
  SubAgent,
  Usage,
  Version,
} from "./types";

export type StepStatus = "running" | "ok" | "fail" | "paused";

export interface ToolCall {
  id: string;
  name: string;
  summary?: string;
  status: StepStatus;
  startedAt: number;
  ms?: number;
}

/** Un paso del recorrido: un nodo del grafo (v2) o una herramienta suelta (v1). */
export interface TraceStep {
  key: string;
  kind: "node" | "tool";
  name: string;
  status: StepStatus;
  startedAt: number;
  ms?: number;
  summary?: string;
  /** Herramientas que usó el sub-agente de este nodo (v2). */
  tools: ToolCall[];
}

/** Pasos que corrieron al mismo tiempo van en la misma fila (los sub-agentes de v2). */
export type TraceRow = TraceStep[];

export interface SqlRun {
  id: string;
  query: string;
  purpose: string;
  rows?: number;
  truncated?: boolean;
  columns?: string[];
  sample?: unknown[][];
  error?: string;
  agent?: SubAgent;
}

export type ApprovalStatus = "pending" | "sending" | "sent";

export interface TurnUsage {
  total: Usage;
  iterations: number;
  byNode?: NodeUsage[];
  stopReason: StopReason;
  trimmedTurns?: number;
  /** Trace id de la respuesta (fase 8): el voto 👍/👎 y la traza en Phoenix se ligan a él. */
  traceId?: string;
  /** Modelos que respondieron (más de uno si el routing subió a Sonnet). */
  models?: string[];
}

export interface RouteInfo {
  intents: string[];
  equipmentCode: string | null;
  offTopic: boolean;
  asksOrder: boolean;
}

export type TurnStatus = "streaming" | "awaiting_approval" | "done" | "error";

export interface Turn {
  id: string;
  version: Version;
  question: string;
  askedAt: string;
  status: TurnStatus;
  startedAt: number;
  finishedAt?: number;
  text: string;
  citations: Citation[];
  rows: TraceRow[];
  sqls: SqlRun[];
  /** Estimaciones de riesgo que usó el agente (fase 12): su fuente es modelo + fecha de corte. */
  risks: RiskEstimate[];
  /** Filtros de modelo que buscar_manual puso solo por un código de alarma (fase 13). */
  manualFilters: string[];
  drafts: (DraftOrder & { advertencias: string[] })[];
  proposal?: Proposal;
  approval?: ApprovalStatus;
  route?: RouteInfo;
  /** Código de equipo que menciona el turno (router en v2, la pregunta en v1). */
  equipmentCodes: string[];
  review?: Review;
  usage?: TurnUsage;
  error?: { code: string; message: string };
  /** Turno de una conversación reabierta: solo pregunta y respuesta, sin recorrido ni citas. */
  restored?: boolean;
  /** La revisión ya avisó con su evento; su nota en el texto se omite (se muestra aparte). */
  skipReviewNote?: boolean;
}

export interface ChatState {
  conversationId: string | null;
  version: Version;
  sourceId: string | null;
  turns: Turn[];
}

export type ChatAction =
  | { type: "ask"; id: string; question: string; now: number; askedAt: string }
  | { type: "event"; turnId: string; event: AgentEvent; now: number }
  | { type: "resume"; turnId: string; now: number }
  | { type: "fail"; turnId: string; code: string; message: string; now: number }
  | { type: "approval_failed"; turnId: string }
  | { type: "attach_proposal"; proposal: Proposal }
  | { type: "load"; conversationId: string; version: Version; sourceId: string | null; turns: StoredTurn[] }
  | { type: "reset"; version?: Version; sourceId?: string | null }
  | { type: "set_version"; version: Version }
  | { type: "set_source"; sourceId: string | null };

export const REVIEW_NOTE_PREFIX = "\n\n⚠️ Revisión automática:";

/** Códigos tipo EX-03 en la pregunta (v1). Los modelos (HX-90) tienen la misma forma; el chip
 *  prueba los candidatos en orden y se queda con el primero que exista en la base. */
export function equipmentCodesIn(text: string): string[] {
  const found = new Set<string>();
  for (const match of text.matchAll(/\b([A-Za-z]{2})-(\d{2})\b/g)) {
    found.add(`${match[1].toUpperCase()}-${match[2]}`);
  }
  return [...found];
}

/** Quita la nota de la revisión del texto guardado (para conversaciones reabiertas). */
export function stripReviewNote(text: string): { text: string; note: string | null } {
  const at = text.indexOf(REVIEW_NOTE_PREFIX);
  if (at === -1) return { text, note: null };
  return {
    text: text.slice(0, at),
    note: text.slice(at + REVIEW_NOTE_PREFIX.length).trim(),
  };
}

const AGENT_NODE: Record<SubAgent, string> = {
  manual: "agente_manual",
  historial: "agente_historial",
  ordenes: "agente_ordenes",
};

export function initialChat(version: Version = "v2", sourceId: string | null = null): ChatState {
  return { conversationId: null, version, sourceId, turns: [] };
}

function newTurn(action: Extract<ChatAction, { type: "ask" }>, version: Version): Turn {
  return {
    id: action.id,
    version,
    question: action.question,
    askedAt: action.askedAt,
    status: "streaming",
    startedAt: action.now,
    text: "",
    citations: [],
    rows: [],
    sqls: [],
    risks: [],
    manualFilters: [],
    drafts: [],
    equipmentCodes: version === "v1" ? equipmentCodesIn(action.question) : [],
  };
}

function mapSteps(rows: TraceRow[], fn: (step: TraceStep) => TraceStep): TraceRow[] {
  return rows.map((row) => row.map(fn));
}

/** Marca como fallidos los pasos que se quedaron corriendo (el stream terminó con error). */
function closeRunning(rows: TraceRow[], status: StepStatus, now: number): TraceRow[] {
  return mapSteps(rows, (step) => ({
    ...step,
    status: step.status === "running" ? status : step.status,
    ms: step.status === "running" ? now - step.startedAt : step.ms,
    tools: step.tools.map((t) =>
      t.status === "running" ? { ...t, status, ms: now - t.startedAt } : t,
    ),
  }));
}

function lastRunningNode(rows: TraceRow[]): boolean {
  const last = rows.at(-1);
  return !!last && last.some((s) => s.kind === "node" && s.status === "running");
}

function findNodeKey(rows: TraceRow[], name: string): string | undefined {
  for (let r = rows.length - 1; r >= 0; r--) {
    const step = rows[r].find((s) => s.kind === "node" && s.name === name);
    if (step) return step.key;
  }
  return undefined;
}

function applyEvent(turn: Turn, event: AgentEvent, now: number): Turn {
  switch (event.event) {
    case "texto": {
      const piece = event.data.texto;
      if (turn.skipReviewNote && piece.startsWith(REVIEW_NOTE_PREFIX)) {
        return { ...turn, skipReviewNote: false };
      }
      return { ...turn, text: turn.text + piece };
    }

    case "nodo": {
      const { nodo, fase, ms } = event.data;
      if (fase === "inicio") {
        const step: TraceStep = {
          key: `${nodo}-${now}-${turn.rows.length}`,
          kind: "node",
          name: nodo,
          status: "running",
          startedAt: now,
          tools: [],
        };
        // Si otro nodo sigue corriendo, este va en paralelo: misma fila.
        const rows = lastRunningNode(turn.rows)
          ? [...turn.rows.slice(0, -1), [...turn.rows.at(-1)!, step]]
          : [...turn.rows, [step]];
        return { ...turn, rows };
      }
      const key = findNodeKey(turn.rows, nodo);
      if (!key) return turn;
      return {
        ...turn,
        rows: mapSteps(turn.rows, (s) =>
          s.key === key
            ? { ...s, status: fase === "pausa" ? "paused" : "ok", ms: ms ?? now - s.startedAt }
            : s,
        ),
      };
    }

    case "herramienta": {
      const call: ToolCall = { id: event.data.id, name: event.data.nombre, status: "running", startedAt: now };
      const agent = event.data.agente;
      const nodeKey = agent ? findNodeKey(turn.rows, AGENT_NODE[agent]) : undefined;
      if (nodeKey) {
        return {
          ...turn,
          rows: mapSteps(turn.rows, (s) => (s.key === nodeKey ? { ...s, tools: [...s.tools, call] } : s)),
        };
      }
      const step: TraceStep = {
        key: `tool-${call.id}`,
        kind: "tool",
        name: call.name,
        status: "running",
        startedAt: now,
        tools: [],
      };
      return { ...turn, rows: [...turn.rows, [step]] };
    }

    case "resultado": {
      const { id, resumen, error } = event.data;
      const status: StepStatus = error ? "fail" : "ok";
      return {
        ...turn,
        rows: mapSteps(turn.rows, (s) => {
          if (s.key === `tool-${id}`) return { ...s, status, summary: resumen, ms: now - s.startedAt };
          if (!s.tools.some((t) => t.id === id)) return s;
          return {
            ...s,
            tools: s.tools.map((t) => (t.id === id ? { ...t, status, summary: resumen, ms: now - t.startedAt } : t)),
          };
        }),
      };
    }

    case "sql": {
      const d = event.data;
      const run: SqlRun = {
        id: `sql-${turn.sqls.length}`,
        query: d.consulta,
        purpose: d.proposito,
        rows: d.filas,
        truncated: d.truncado,
        columns: d.columnas,
        sample: d.muestra,
        error: d.error,
        agent: d.agente,
      };
      return { ...turn, sqls: [...turn.sqls, run] };
    }

    case "riesgo":
      return { ...turn, risks: [...turn.risks, event.data] };

    case "filtro_manual":
      return turn.manualFilters.includes(event.data.nota)
        ? turn
        : { ...turn, manualFilters: [...turn.manualFilters, event.data.nota] };

    case "borrador": {
      // v1: la orden en borrador. v2: la orden ya resuelta (confirmada o descartada) al reanudar.
      const drafts = [...turn.drafts.filter((d) => d.id !== event.data.id), event.data];
      return { ...turn, drafts };
    }

    case "citas":
      return { ...turn, citations: [...turn.citations, ...event.data.citas] };

    case "ruta": {
      const r = event.data;
      return {
        ...turn,
        route: { intents: r.intenciones, equipmentCode: r.equipo_codigo, offTopic: r.fuera_de_tema, asksOrder: r.pide_orden },
        equipmentCodes: r.equipo_codigo ? [r.equipo_codigo] : turn.equipmentCodes,
      };
    }

    case "aprobacion_requerida":
      return { ...turn, proposal: event.data.propuesta, approval: "pending" };

    case "revision":
      return { ...turn, review: event.data, skipReviewNote: event.data.advertencias.length > 0 };

    case "error":
      return {
        ...turn,
        status: "error",
        error: { code: event.data.codigo, message: event.data.mensaje },
        rows: closeRunning(turn.rows, "fail", now),
        finishedAt: now,
      };

    case "uso": {
      const d = event.data;
      const usage: TurnUsage = {
        total: d.uso,
        iterations: d.iteraciones,
        byNode: d.por_nodo,
        stopReason: d.stop_reason,
        trimmedTurns: d.turnos_recortados,
        traceId: d.trace_id ?? undefined,
        models: d.modelos,
      };
      if (turn.status === "error" || d.stop_reason === "error") {
        return { ...turn, usage, status: "error", rows: closeRunning(turn.rows, "fail", now), finishedAt: now };
      }
      const paused = d.stop_reason === "esperando_aprobacion";
      return {
        ...turn,
        usage,
        status: paused ? "awaiting_approval" : "done",
        rows: closeRunning(turn.rows, paused ? "paused" : "ok", now),
        finishedAt: now,
        approval: paused ? "pending" : turn.approval === "sending" ? "sent" : turn.approval,
      };
    }
  }
}

function updateTurn(state: ChatState, turnId: string, fn: (turn: Turn) => Turn): ChatState {
  return { ...state, turns: state.turns.map((t) => (t.id === turnId ? fn(t) : t)) };
}

export function chatReducer(state: ChatState, action: ChatAction): ChatState {
  switch (action.type) {
    case "ask":
      return { ...state, turns: [...state.turns, newTurn(action, state.version)] };

    case "event": {
      const next = updateTurn(state, action.turnId, (t) => applyEvent(t, action.event, action.now));
      if (action.event.event === "uso" || action.event.event === "aprobacion_requerida") {
        return { ...next, conversationId: action.event.data.conversacion_id };
      }
      return next;
    }

    case "resume":
      // La persona aprobó o rechazó: el mismo turno sigue con el stream de /reanudar.
      return updateTurn(state, action.turnId, (t) => ({
        ...t,
        status: "streaming",
        approval: "sending",
        finishedAt: undefined,
        error: undefined,
      }));

    case "approval_failed":
      return updateTurn(state, action.turnId, (t) => ({ ...t, status: "awaiting_approval", approval: "pending" }));

    case "attach_proposal": {
      // Conversación v2 reabierta que quedó pausada: la propuesta viene de /v2/agente/pendientes.
      const waiting = [...state.turns].reverse().find((t) => t.status === "awaiting_approval");
      if (!waiting) return state;
      return updateTurn(state, waiting.id, (t) => ({ ...t, proposal: action.proposal, approval: "pending" }));
    }

    case "fail":
      return updateTurn(state, action.turnId, (t) => ({
        ...t,
        status: "error",
        error: { code: action.code, message: action.message },
        rows: closeRunning(t.rows, "fail", action.now),
        finishedAt: action.now,
      }));

    case "load":
      return {
        conversationId: action.conversationId,
        version: action.version,
        sourceId: action.sourceId,
        turns: action.turns.map((stored, i) => {
          const { text, note } = stripReviewNote(stored.respuesta ?? "");
          const waiting = stored.respuesta === null;
          return {
            id: `${action.conversationId}-${i}`,
            version: action.version,
            question: stored.pregunta,
            askedAt: stored.creado_en ?? "",
            status: waiting ? "awaiting_approval" : "done",
            startedAt: 0,
            text,
            citations: [],
            rows: [],
            sqls: [],
            risks: [],
            manualFilters: [],
            drafts: [],
            equipmentCodes: equipmentCodesIn(stored.pregunta),
            review: note
              ? {
                  con_fuente: true,
                  datos_concretos: true,
                  numeros_revisados: 0,
                  numeros_verificados: 0,
                  numeros_no_verificados: [],
                  advertencias: [note],
                }
              : undefined,
            usage: {
              total: { modelo: "", ...stored.uso },
              traceId: stored.uso.trace_id ?? undefined,
              iterations: 0,
              stopReason: waiting ? "esperando_aprobacion" : "end_turn",
            },
            restored: true,
          } satisfies Turn;
        }),
      };

    case "reset":
      return initialChat(action.version ?? state.version, action.sourceId === undefined ? state.sourceId : action.sourceId);

    case "set_version":
      return state.turns.length ? state : { ...state, version: action.version };

    case "set_source":
      return state.turns.length ? state : { ...state, sourceId: action.sourceId };
  }
}

/** Cuántos pasos tuvo el recorrido (nodos y herramientas) y cuánto tardó, para el resumen. */
export function traceSummary(turn: Turn): { steps: number; seconds: number | null } {
  let steps = 0;
  for (const row of turn.rows) {
    for (const step of row) steps += 1 + step.tools.length;
  }
  const seconds = turn.finishedAt ? (turn.finishedAt - turn.startedAt) / 1000 : null;
  return { steps, seconds };
}

export function isBusy(state: ChatState): boolean {
  return state.turns.some((t) => t.status === "streaming");
}

export function pendingTurn(state: ChatState): Turn | undefined {
  return state.turns.find((t) => t.status === "awaiting_approval" && t.proposal && t.approval !== "sent");
}
