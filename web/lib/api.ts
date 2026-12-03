// Llamadas a la API. Todo pasa por /api/*, que Next reenvía a FastAPI (rewrites en next.config.ts):
// el navegador ve un solo origen, así que no hace falta CORS.

export const API_BASE = "/api";

/** Error HTTP de la API con el `detail` de FastAPI ya convertido en texto. */
export class ApiError extends Error {
  constructor(
    readonly status: number,
    message: string,
    readonly code?: string,
  ) {
    super(message);
    this.name = "ApiError";
  }
}

/** FastAPI manda `detail` como texto o, en errores de validación (422), como lista. */
export function detailText(detail: unknown): string | null {
  if (typeof detail === "string") return detail;
  if (Array.isArray(detail)) {
    const parts = detail
      .map((d) => (d && typeof d === "object" && "msg" in d ? String((d as { msg: unknown }).msg) : null))
      .filter(Boolean);
    return parts.length ? parts.join(". ") : null;
  }
  return null;
}

/** Mensaje claro según el status, para cuando el backend no manda `detail` útil. */
export function fallbackMessage(status: number): string {
  if (status === 404) return "No se encontró.";
  if (status === 409) return "Hay un conflicto con el estado actual. Recarga e intenta de nuevo.";
  if (status === 413) return "El archivo es demasiado grande.";
  if (status === 422) return "Los datos enviados no son válidos.";
  if (status === 429) return "Se alcanzó el límite de uso de Anthropic. Intenta en unos minutos.";
  if (status === 500) return "Error interno de la API.";
  if (status === 502 || status === 504) return "La API no pudo hablar con Claude. Intenta de nuevo.";
  if (status === 503) return "El servicio de IA no está disponible.";
  return `La API respondió ${status}.`;
}

export async function errorFromResponse(response: Response): Promise<ApiError> {
  let message: string | null = null;
  try {
    const body = (await response.json()) as { detail?: unknown };
    message = detailText(body.detail);
  } catch {
    // sin cuerpo JSON (por ejemplo, la API está apagada y responde el proxy de Next)
  }
  if (!message && response.status === 500) {
    message = "No se pudo conectar con la API. ¿Está corriendo en el puerto 8000?";
  }
  return new ApiError(response.status, message ?? fallbackMessage(response.status));
}

/** Convierte cualquier error en un mensaje para mostrar. */
export function errorMessage(error: unknown): string {
  if (error instanceof ApiError) return error.message;
  if (error instanceof DOMException && error.name === "AbortError") return "Se canceló.";
  if (error instanceof TypeError) return "No se pudo conectar con el servidor.";
  return error instanceof Error ? error.message : "Error desconocido.";
}

export async function apiFetch<T>(path: string, init?: RequestInit): Promise<T> {
  const response = await fetch(`${API_BASE}${path}`, init);
  if (!response.ok) throw await errorFromResponse(response);
  if (response.status === 204) return undefined as T;
  return (await response.json()) as T;
}

export function postJson<T>(path: string, body: unknown): Promise<T> {
  return apiFetch<T>(path, {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify(body),
  });
}

export function manualPageImageUrl(manualId: string, page: number): string {
  return `${API_BASE}/v1/manuales/${manualId}/paginas/${page}/imagen`;
}
