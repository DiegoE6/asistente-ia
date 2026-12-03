// Formatos en español de México. El costo se muestra en dólares (así lo cobra Anthropic).

const LOCALE = "es-MX";

// Sin style "currency": en es-MX el dólar se escribe "USD 0.0021"; aquí va "$0.0021 USD".
const usd = new Intl.NumberFormat(LOCALE, { minimumFractionDigits: 4, maximumFractionDigits: 6 });

const integer = new Intl.NumberFormat(LOCALE);

/** $0.0021 USD. Con 4 a 6 decimales porque una pregunta cuesta fracciones de centavo. */
export function formatUsd(value: number): string {
  return `$${usd.format(value)} USD`;
}

export function formatInt(value: number): string {
  return integer.format(value);
}

export function formatTokens(input: number, output: number): string {
  return `${formatInt(input)} entrada, ${formatInt(output)} salida`;
}

export function formatSeconds(seconds: number): string {
  return `${seconds.toLocaleString(LOCALE, { minimumFractionDigits: 1, maximumFractionDigits: 1 })} s`;
}

export function formatMs(ms: number): string {
  return ms < 1000 ? `${Math.round(ms)} ms` : formatSeconds(ms / 1000);
}

export function formatBytes(bytes: number): string {
  if (bytes < 1024) return `${bytes} B`;
  if (bytes < 1024 * 1024) return `${(bytes / 1024).toLocaleString(LOCALE, { maximumFractionDigits: 1 })} KB`;
  return `${(bytes / 1024 / 1024).toLocaleString(LOCALE, { maximumFractionDigits: 1 })} MB`;
}

/** 3 dic 2026, 14:05 */
export function formatDateTime(iso: string): string {
  const date = new Date(iso);
  if (Number.isNaN(date.getTime())) return "";
  return date.toLocaleString(LOCALE, { day: "numeric", month: "short", year: "numeric", hour: "2-digit", minute: "2-digit" });
}

/** 14:05 */
export function formatTime(iso: string): string {
  const date = new Date(iso);
  if (Number.isNaN(date.getTime())) return "";
  return date.toLocaleTimeString(LOCALE, { hour: "2-digit", minute: "2-digit" });
}

/** "hace 5 min", "ayer", "3 dic" para la barra de conversaciones. */
export function formatRelative(iso: string, now: Date = new Date()): string {
  const date = new Date(iso);
  const diff = (now.getTime() - date.getTime()) / 1000;
  if (Number.isNaN(diff)) return "";
  if (diff < 60) return "hace un momento";
  if (diff < 3600) return `hace ${Math.floor(diff / 60)} min`;
  if (diff < 86400 && now.getDate() === date.getDate()) return `hace ${Math.floor(diff / 3600)} h`;
  const yesterday = new Date(now);
  yesterday.setDate(now.getDate() - 1);
  if (date.toDateString() === yesterday.toDateString()) return "ayer";
  return date.toLocaleDateString(LOCALE, { day: "numeric", month: "short" });
}

/** Texto de una celda de la tabla SQL. */
export function formatCell(value: unknown): string {
  if (value === null || value === undefined) return "—";
  if (typeof value === "number") return Number.isInteger(value) ? String(value) : value.toLocaleString(LOCALE);
  if (typeof value === "boolean") return value ? "sí" : "no";
  return String(value);
}

export function plural(n: number, one: string, many: string): string {
  return `${formatInt(n)} ${n === 1 ? one : many}`;
}
