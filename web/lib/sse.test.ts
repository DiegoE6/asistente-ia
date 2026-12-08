import { describe, expect, it } from "vitest";

import { agentEvents, toAgentEvent } from "./agent-stream";
import { readSse, SseParser } from "./sse";

function streamOf(chunks: (string | Uint8Array)[]): ReadableStream<Uint8Array> {
  const encoder = new TextEncoder();
  return new ReadableStream({
    start(controller) {
      for (const chunk of chunks) controller.enqueue(typeof chunk === "string" ? encoder.encode(chunk) : chunk);
      controller.close();
    },
  });
}

async function collect<T>(gen: AsyncGenerator<T>): Promise<T[]> {
  const out: T[] = [];
  for await (const item of gen) out.push(item);
  return out;
}

describe("SseParser", () => {
  it("separa varios eventos de un mismo pedazo", () => {
    const parser = new SseParser();
    const events = parser.push('event: texto\ndata: {"texto":"Hola"}\n\nevent: texto\ndata: {"texto":" mundo"}\n\n');
    expect(events).toEqual([
      { event: "texto", data: '{"texto":"Hola"}' },
      { event: "texto", data: '{"texto":" mundo"}' },
    ]);
  });

  it("junta un evento partido en varios pedazos", () => {
    const parser = new SseParser();
    expect(parser.push("event: tex")).toEqual([]);
    expect(parser.push('to\ndata: {"texto"')).toEqual([]);
    expect(parser.push(':"a"}\n')).toEqual([]);
    expect(parser.push("\n")).toEqual([{ event: "texto", data: '{"texto":"a"}' }]);
  });

  it("acepta CRLF, también partido entre dos pedazos", () => {
    const parser = new SseParser();
    expect(parser.push("event: uso\r\ndata: {}\r")).toEqual([]);
    // El \n que completa el \r\n no debe contar como línea vacía extra.
    expect(parser.push("\n")).toEqual([]);
    expect(parser.push("\r\n")).toEqual([{ event: "uso", data: "{}" }]);
  });

  it("une las líneas data y omite comentarios y campos desconocidos", () => {
    const parser = new SseParser();
    const events = parser.push(": ping\n\nevent: x\nid: 7\ndata: uno\ndata:dos\nretry: 10\n\n");
    expect(events).toEqual([{ event: "x", data: "uno\ndos" }]);
  });

  it("sin línea event usa 'message'", () => {
    expect(new SseParser().push("data: 1\n\n")).toEqual([{ event: "message", data: "1" }]);
  });

  it("flush entrega un evento sin línea vacía final", () => {
    const parser = new SseParser();
    parser.push("event: uso\ndata: {}");
    expect(parser.flush()).toEqual([{ event: "uso", data: "{}" }]);
  });
});

describe("readSse", () => {
  it("decodifica un acento partido entre dos pedazos", async () => {
    const bytes = new TextEncoder().encode('event: texto\ndata: {"texto":"Revisión"}\n\n');
    const cut = bytes.indexOf(0xc3) + 1; // a la mitad de la "ó" (2 bytes en UTF-8)
    const events = await collect(readSse(streamOf([bytes.slice(0, cut), bytes.slice(cut)])));
    expect(JSON.parse(events[0].data)).toEqual({ texto: "Revisión" });
  });
});

describe("agentEvents", () => {
  it("parsea el JSON y avisa si el stream se corta sin `uso`", async () => {
    const events = await collect(agentEvents(streamOf(['event: texto\ndata: {"texto":"a"}\n\n'])));
    expect(events[0]).toEqual({ event: "texto", data: { texto: "a" } });
    expect(events[1]).toMatchObject({ event: "error", data: { codigo: "conexion_interrumpida" } });
  });

  it("no agrega error si llegó `uso`", async () => {
    const events = await collect(
      agentEvents(streamOf(['event: uso\ndata: {"uso":{},"iteraciones":1,"conversacion_id":"c","prompt_version":"p","stop_reason":"end_turn"}\n\n'])),
    );
    expect(events.map((e) => e.event)).toEqual(["uso"]);
  });

  it("JSON roto se vuelve error y los eventos desconocidos se ignoran", () => {
    expect(toAgentEvent({ event: "otro", data: "{}" })).toBeNull();
    expect(toAgentEvent({ event: "riesgo", data: '{"version":"riesgo_v1"}' })).toMatchObject({ event: "riesgo" });
    expect(toAgentEvent({ event: "sql", data: "{roto" })).toMatchObject({
      event: "error",
      data: { codigo: "evento_invalido" },
    });
  });
});
