// Parser de Server-Sent Events para respuestas de fetch.
//
// Por qué no EventSource: solo hace GET y no manda cuerpo, y el agente se llama con POST y JSON.
// Además, con fetch se lee el status HTTP (409, 503...) antes de que empiece el stream y se
// cancela con AbortController.
//
// Formato (https://html.spec.whatwg.org/multipage/server-sent-events.html): cada evento son
// líneas `campo: valor` y termina con una línea vacía. `data:` puede repetirse (se une con \n);
// las líneas que empiezan con `:` son comentarios (keep-alive).

export interface RawEvent {
  event: string;
  data: string;
}

/** Acumula texto y devuelve los eventos completos. Lo que falte de un evento se queda para la
 *  siguiente llamada: un pedazo de red puede cortar un evento (o una línea) a la mitad. */
export class SseParser {
  private buffer = "";
  private pendingCr = false;

  push(chunk: string): RawEvent[] {
    // Normaliza \r\n y \r a \n para buscar la línea vacía con una sola regla. Un \r al final
    // puede ser la mitad de un \r\n cuyo \n llega en el siguiente pedazo: se guarda aparte para
    // no contarlo como dos saltos de línea.
    let text = (this.pendingCr ? "\r" : "") + chunk;
    this.pendingCr = text.endsWith("\r");
    if (this.pendingCr) text = text.slice(0, -1);
    this.buffer += text.replace(/\r\n?/g, "\n");
    const events: RawEvent[] = [];
    let end = this.buffer.indexOf("\n\n");
    while (end !== -1) {
      const block = this.buffer.slice(0, end);
      this.buffer = this.buffer.slice(end + 2);
      const parsed = parseBlock(block);
      if (parsed) events.push(parsed);
      end = this.buffer.indexOf("\n\n");
    }
    return events;
  }

  /** Lo que quedó sin línea vacía final cuando el stream se cerró (normalmente nada). */
  flush(): RawEvent[] {
    const rest = this.buffer;
    this.buffer = "";
    this.pendingCr = false;
    const parsed = rest.trim() ? parseBlock(rest) : null;
    return parsed ? [parsed] : [];
  }
}

function parseBlock(block: string): RawEvent | null {
  let event = "message";
  const data: string[] = [];
  for (const line of block.split("\n")) {
    if (line === "" || line.startsWith(":")) continue;
    const colon = line.indexOf(":");
    const field = colon === -1 ? line : line.slice(0, colon);
    let value = colon === -1 ? "" : line.slice(colon + 1);
    if (value.startsWith(" ")) value = value.slice(1);
    if (field === "event") event = value;
    else if (field === "data") data.push(value);
    // `id` y `retry` no se usan.
  }
  if (data.length === 0) return null;
  return { event, data: data.join("\n") };
}

/** Lee un body de fetch como eventos SSE. `TextDecoder` con `stream: true` respeta los
 *  caracteres de varios bytes (acentos, ⚠️) que quedan partidos entre dos pedazos. */
export async function* readSse(body: ReadableStream<Uint8Array>): AsyncGenerator<RawEvent> {
  const reader = body.getReader();
  const decoder = new TextDecoder();
  const parser = new SseParser();
  try {
    while (true) {
      const { done, value } = await reader.read();
      if (done) break;
      yield* parser.push(decoder.decode(value, { stream: true }));
    }
    yield* parser.push(decoder.decode());
    yield* parser.flush();
  } finally {
    reader.releaseLock();
  }
}
