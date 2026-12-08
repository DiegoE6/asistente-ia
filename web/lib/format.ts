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

const READING_LABELS: Record<string, [string, string]> = {
  vibracion_mm_s: ["Vibración", "mm/s"],
  temperatura_c: ["Temperatura", "°C"],
  presion_bar: ["Presión", "bar"],
  corriente_a: ["Corriente", "A"],
};

/** Lecturas del sensor como etiquetas: [["Vibración", "8.2 mm/s"], ...] en orden fijo. */
export function formatReadings(readings: Record<string, number | undefined>): [string, string][] {
  return Object.entries(READING_LABELS)
    .filter(([key]) => typeof readings[key] === "number")
    .map(([key, [label, unit]]) => [label, `${(readings[key] as number).toLocaleString(LOCALE, { maximumFractionDigits: 2 })} ${unit}`]);
}

/** "en 3 min", "en 45 s", "ya" para el próximo intento de una entrega. */
export function formatUntil(iso: string, now: Date = new Date()): string {
  const seconds = Math.round((new Date(iso).getTime() - now.getTime()) / 1000);
  if (Number.isNaN(seconds)) return "";
  if (seconds <= 0) return "ya";
  if (seconds < 60) return `en ${seconds} s`;
  return `en ${Math.ceil(seconds / 60)} min`;
}

/** Probabilidad 0–1 como porcentaje entero: 0.597 → "60 %". */
export function formatPercent(value: number): string {
  return `${Math.round(value * 100)} %`;
}

/** "2026-11-30" → "30 nov 2026" (fecha sin hora: no se convierte de zona horaria). */
export function formatDay(isoDate: string): string {
  const [y, m, d] = isoDate.split("-").map(Number);
  const months = ["ene", "feb", "mar", "abr", "may", "jun", "jul", "ago", "sep", "oct", "nov", "dic"];
  return `${d} ${months[m - 1]} ${y}`;
}
