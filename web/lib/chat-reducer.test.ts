import { describe, expect, it } from "vitest";

import { chatReducer, equipmentCodesIn, initialChat, pendingTurn, traceSummary, type ChatState } from "./chat-reducer";
import type { AgentEvent, Proposal } from "./types";

const USAGE = { modelo: "claude-haiku-5-5", tokens_entrada: 100, tokens_salida: 20, costo_usd: 0.001 };

function run(state: ChatState, events: AgentEvent[], turnId = "t1", start = 1000): ChatState {
  return events.reduce((s, event, i) => chatReducer(s, { type: "event", turnId, event, now: start + (i + 1) * 100 }), state);
}

function ask(version: "v1" | "v2", question: string): ChatState {
  const state = chatReducer(initialChat(), { type: "set_version", version });
  return chatReducer(state, { type: "ask", id: "t1", question, now: 1000, askedAt: "2026-12-03T10:00:00Z" });
}

const proposal: Proposal = {
  id: "o1",
  conversacion_id: "c1",
  fuente_id: "f1",
  equipo_codigo: "EX-03",
  equipo_verificado: true,
  tipo: "correctiva",
  descripcion: "Revisar el calentador de la zona 2",
  prioridad: "alta",
  codigo_alarma: "E-214",
  justificacion: "Alarma repetida",
  advertencias: [],
};

describe("v1", () => {
  it("herramientas en filas propias, SQL con muestra y orden en borrador", () => {
    const state = run(ask("v1", "¿Qué le pasó a la ex-03 ayer?"), [
      { event: "herramienta", data: { id: "a", nombre: "consultar_historial", entrada: {} } },
      { event: "resultado", data: { id: "a", nombre: "consultar_historial", resumen: "3 filas", error: false } },
      {
        event: "sql",
        data: { consulta: "select 1", proposito: "contar", filas: 26, truncado: false, columnas: ["n"], muestra: [[1]] },
      },
      { event: "herramienta", data: { id: "b", nombre: "crear_borrador_orden", entrada: {} } },
      { event: "resultado", data: { id: "b", nombre: "crear_borrador_orden", resumen: "borrador", error: false } },
      {
        event: "borrador",
        data: {
          ...proposal,
          conversacion_id: "c1",
          estado: "borrador",
          creado_en: "",
          resuelto_en: null,
          resuelto_por: null,
          advertencias: [],
        },
      },
      { event: "texto", data: { texto: "Listo" } },
      { event: "citas", data: { citas: [] } },
      { event: "uso", data: { uso: USAGE, iteraciones: 3, conversacion_id: "c1", prompt_version: "agente_v1", stop_reason: "end_turn" } },
    ]);
    const turn = state.turns[0];
    expect(turn.equipmentCodes).toEqual(["EX-03"]);
    expect(turn.rows).toHaveLength(2);
    expect(turn.rows[0][0]).toMatchObject({ kind: "tool", status: "ok", summary: "3 filas", ms: 100 });
    expect(turn.sqls[0]).toMatchObject({ rows: 26, columns: ["n"], sample: [[1]] });
    expect(turn.drafts[0].estado).toBe("borrador");
    expect(turn.status).toBe("done");
    expect(state.conversationId).toBe("c1");
    expect(traceSummary(turn)).toEqual({ steps: 2, seconds: 0.9 });
  });
});

describe("riesgo (fase 12)", () => {
  it("el evento riesgo queda como fuente del turno", () => {
    const estimate = {
      modelo: "gradient_boosting",
      version: "riesgo_v1",
      fecha_corte: "2026-11-30",
      horizonte_dias: 14,
      aviso: "Estimación con datos SIMULADOS.",
      equipos: [{ equipo: "EX-04", nombre: "Extrusora 4", probabilidad: 0.6, nivel: "alto" as const, factores: ["85 días sin correctiva"] }],
    };
    const state = run(ask("v1", "¿qué equipo reviso primero?"), [
      { event: "herramienta", data: { id: "r", nombre: "riesgo_de_falla", entrada: {} } },
      { event: "resultado", data: { id: "r", nombre: "riesgo_de_falla", resumen: "ranking: EX-04 alto", error: false } },
      { event: "riesgo", data: estimate },
    ]);
    expect(state.turns[0].risks).toEqual([estimate]);
    expect(state.turns[0].sqls).toEqual([]);
  });

  it("los turnos reabiertos no traen riesgo", () => {
    const state = chatReducer(initialChat(), {
      type: "load",
      conversationId: "c1",
      version: "v1",
      sourceId: null,
      turns: [{ pregunta: "hola", respuesta: "hola", uso: { tokens_entrada: 1, tokens_salida: 1, costo_usd: 0 }, creado_en: null }],
    });
    expect(state.turns[0].risks).toEqual([]);
  });
});

describe("v2", () => {
  it("sub-agentes en paralelo en la misma fila, herramientas dentro de su nodo y citas", () => {
    const state = run(ask("v2", "¿Qué es la E-214?"), [
      { event: "nodo", data: { nodo: "entrada", fase: "inicio" } },
      { event: "nodo", data: { nodo: "entrada", fase: "fin", ms: 3 } },
      { event: "nodo", data: { nodo: "router", fase: "inicio" } },
      { event: "ruta", data: { intenciones: ["manual", "historial"], equipo_codigo: "EX-03", fuera_de_tema: false, pide_orden: false } },
      { event: "nodo", data: { nodo: "router", fase: "fin", ms: 800 } },
      { event: "nodo", data: { nodo: "agente_manual", fase: "inicio" } },
      { event: "nodo", data: { nodo: "agente_historial", fase: "inicio" } },
      { event: "herramienta", data: { id: "h1", nombre: "consultar_historial", entrada: {}, agente: "historial" } },
      { event: "herramienta", data: { id: "m1", nombre: "buscar_manual", entrada: {}, agente: "manual" } },
      { event: "resultado", data: { id: "m1", nombre: "buscar_manual", resumen: "5 fragmentos", error: false, agente: "manual" } },
      { event: "resultado", data: { id: "h1", nombre: "consultar_historial", resumen: "error", error: true, agente: "historial" } },
      { event: "nodo", data: { nodo: "agente_historial", fase: "fin", ms: 1500 } },
      { event: "nodo", data: { nodo: "agente_manual", fase: "fin", ms: 2000 } },
      { event: "nodo", data: { nodo: "sintesis", fase: "inicio" } },
      { event: "texto", data: { texto: "Es una alarma [1]." } },
      {
        event: "citas",
        data: {
          citas: [
            { numero: 1, manual: "HX-90", manual_id: "m", pagina: 12, seccion: "Alarmas", fragmento_id: "f", texto_citado: "E-214" },
          ],
        },
      },
      { event: "nodo", data: { nodo: "sintesis", fase: "fin", ms: 900 } },
      { event: "nodo", data: { nodo: "revision_salida", fase: "inicio" } },
      {
        event: "revision",
        data: {
          con_fuente: true,
          datos_concretos: true,
          numeros_revisados: 2,
          numeros_verificados: 1,
          numeros_no_verificados: ["90"],
          advertencias: ["El número 90 no aparece en las fuentes."],
        },
      },
      { event: "texto", data: { texto: "\n\n⚠️ Revisión automática: El número 90 no aparece en las fuentes." } },
      { event: "nodo", data: { nodo: "revision_salida", fase: "fin", ms: 1 } },
      {
        event: "uso",
        data: { uso: USAGE, iteraciones: 9, por_nodo: [], conversacion_id: "c2", prompt_version: "grafo_v1", stop_reason: "end_turn" },
      },
    ]);
    const turn = state.turns[0];
    expect(turn.rows.map((row) => row.map((s) => s.name))).toEqual([
      ["entrada"],
      ["router"],
      ["agente_manual", "agente_historial"],
      ["sintesis"],
      ["revision_salida"],
    ]);
    const [manual, history] = turn.rows[2];
    expect(manual.tools).toMatchObject([{ id: "m1", status: "ok", summary: "5 fragmentos" }]);
    expect(history.tools).toMatchObject([{ id: "h1", status: "fail" }]);
    expect(history.ms).toBe(1500);
    expect(turn.equipmentCodes).toEqual(["EX-03"]);
    expect(turn.citations).toHaveLength(1);
    // La nota de la revisión se muestra aparte, no dentro del texto.
    expect(turn.text).toBe("Es una alarma [1].");
    expect(turn.review?.advertencias).toHaveLength(1);
    expect(turn.status).toBe("done");
  });

  it("pausa por aprobación y continúa en el mismo turno al reanudar", () => {
    let state = run(ask("v2", "Abre una orden para la EX-03"), [
      { event: "nodo", data: { nodo: "agente_ordenes", fase: "inicio" } },
      { event: "nodo", data: { nodo: "agente_ordenes", fase: "fin", ms: 10 } },
      { event: "nodo", data: { nodo: "aprobacion", fase: "inicio" } },
      { event: "nodo", data: { nodo: "aprobacion", fase: "pausa" } },
      { event: "aprobacion_requerida", data: { conversacion_id: "c3", propuesta: proposal } },
      {
        event: "uso",
        data: { uso: USAGE, iteraciones: 4, conversacion_id: "c3", prompt_version: "grafo_v1", stop_reason: "esperando_aprobacion" },
      },
    ]);
    expect(state.turns[0].status).toBe("awaiting_approval");
    expect(state.turns[0].rows.at(-1)![0].status).toBe("paused");
    expect(pendingTurn(state)?.proposal?.id).toBe("o1");

    state = chatReducer(state, { type: "resume", turnId: "t1", now: 5000 });
    expect(state.turns[0]).toMatchObject({ status: "streaming", approval: "sending" });
    expect(pendingTurn(state)).toBeUndefined();

    state = run(
      state,
      [
        { event: "nodo", data: { nodo: "aprobacion", fase: "inicio" } },
        {
          event: "borrador",
          data: {
            ...proposal,
            estado: "confirmada",
            creado_en: "",
            resuelto_en: "",
            resuelto_por: "Ana",
            advertencias: [],
          },
        },
        { event: "texto", data: { texto: "\n\nOrden confirmada por Ana." } },
        { event: "nodo", data: { nodo: "aprobacion", fase: "fin", ms: 5 } },
        {
          event: "uso",
          data: { uso: USAGE, iteraciones: 4, conversacion_id: "c3", prompt_version: "grafo_v1", stop_reason: "end_turn" },
        },
      ],
      "t1",
      5000,
    );
    const turn = state.turns[0];
    expect(turn).toMatchObject({ status: "done", approval: "sent" });
    expect(turn.drafts[0].estado).toBe("confirmada");
    expect(turn.text).toContain("confirmada por Ana");
  });

  it("un error a la mitad cierra los pasos que seguían corriendo", () => {
    const state = run(ask("v2", "hola"), [
      { event: "nodo", data: { nodo: "router", fase: "inicio" } },
      { event: "error", data: { codigo: "sin_creditos", mensaje: "Sin créditos" } },
      {
        event: "uso",
        data: { uso: USAGE, iteraciones: 0, conversacion_id: "c4", prompt_version: "grafo_v1", stop_reason: "error" },
      },
    ]);
    const turn = state.turns[0];
    expect(turn.status).toBe("error");
    expect(turn.error?.code).toBe("sin_creditos");
    expect(turn.rows[0][0].status).toBe("fail");
  });
});

describe("conversaciones", () => {
  it("al reabrir separa la nota de la revisión y marca el turno sin terminar", () => {
    const state = chatReducer(initialChat(), {
      type: "load",
      conversationId: "c5",
      version: "v2",
      sourceId: null,
      turns: [
        {
          pregunta: "¿E-214?",
          respuesta: "Respuesta\n\n⚠️ Revisión automática: Falta cita.",
          uso: { tokens_entrada: 1, tokens_salida: 1, costo_usd: 0.01 },
          creado_en: null,
        },
        { pregunta: "Abre orden EX-03", respuesta: null, uso: { tokens_entrada: 0, tokens_salida: 0, costo_usd: 0 }, creado_en: null },
      ],
    });
    expect(state.turns[0]).toMatchObject({ text: "Respuesta", restored: true, status: "done" });
    expect(state.turns[0].review?.advertencias).toEqual(["Falta cita."]);
    expect(state.turns[1].status).toBe("awaiting_approval");

    const withProposal = chatReducer(state, { type: "attach_proposal", proposal });
    expect(pendingTurn(withProposal)?.id).toBe("c5-1");
  });

  it("la versión y la base solo cambian con la conversación vacía", () => {
    const state = ask("v1", "hola");
    expect(chatReducer(state, { type: "set_version", version: "v2" }).version).toBe("v1");
    expect(chatReducer(state, { type: "reset" }).turns).toEqual([]);
  });
});

describe("equipmentCodesIn", () => {
  it("encuentra códigos sin distinguir mayúsculas y sin repetir", () => {
    expect(equipmentCodesIn("La ex-03 y la EX-03, modelo HX-90, alarma E-214")).toEqual(["EX-03", "HX-90"]);
  });
});

describe("filtro_manual (fase 13)", () => {
  it("la nota del filtro automático queda en el turno, sin repetirse", () => {
    const nota = "filtrado por HC-55 por la alarma E-150";
    const state = run(ask("v1", "¿qué reviso por la alarma E-150?"), [
      { event: "filtro_manual", data: { nota } },
      { event: "filtro_manual", data: { nota } },
    ]);
    expect(state.turns[0].manualFilters).toEqual([nota]);
  });
});
