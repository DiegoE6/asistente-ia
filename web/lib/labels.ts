// Nombres para mostrar y fotos por tipo de equipo (créditos en public/img/CREDITOS.md).

export interface Photo {
  src: string;
  alt: string;
  /** Qué parte de la foto se conserva al recortarla en franjas (object-position). */
  focus?: string;
}

const PHOTOS = {
  extrusora: { src: "/img/equipos/extrusora.webp", alt: "Rodillos y bobina de película de una extrusora" },
  inyectora: { src: "/img/equipos/inyectora.webp", alt: "Inyectora de plástico con tolva y controlador" },
  compresor: { src: "/img/equipos/compresor.webp", alt: "Tanques de aire comprimido en un cuarto de compresores" },
  chiller: { src: "/img/equipos/chiller.webp", alt: "Enfriadores industriales en azotea" },
  banda: { src: "/img/equipos/banda.webp", alt: "Pasillo de planta con banda transportadora" },
  panel: { src: "/img/panel-control.webp", alt: "Tablero de control con manómetros y palancas", focus: "50% 22%" },
} satisfies Record<string, Photo>;

export type PhotoKey = keyof typeof PHOTOS;

function normalize(text: string): string {
  return text.normalize("NFD").replace(/[\u0300-\u036f]/g, "").toLowerCase();
}

/** Foto según el tipo de equipo de la base (`equipos.tipo`). Lo que no se reconoce usa la banda. */
export function photoForType(type: string | null | undefined): Photo {
  const t = normalize(type ?? "");
  if (t.includes("extrus")) return PHOTOS.extrusora;
  if (t.includes("inyect")) return PHOTOS.inyectora;
  if (t.includes("compres")) return PHOTOS.compresor;
  if (t.includes("chiller") || t.includes("enfria")) return PHOTOS.chiller;
  return PHOTOS.banda;
}

/** Modelos de los manuales de ejemplo → tipo de equipo, para la portada del manual. */
const MODEL_TYPES: Record<string, string> = {
  "HX-90": "Extrusora",
  "HM-250": "Inyectora",
  "HC-55": "Compresor",
  "GC-40": "Chiller",
  "TF-80": "Torre de enfriamiento",
};

/** Portada de un manual: la foto de su tipo de equipo si se conoce el modelo; si no, el tablero. */
export function photoForManual(model: string | null | undefined, fileName = ""): Photo {
  const key = (model ?? "").toUpperCase();
  if (MODEL_TYPES[key]) return photoForType(MODEL_TYPES[key]);
  const byName = Object.keys(MODEL_TYPES).find((m) => fileName.toUpperCase().includes(m));
  return byName ? photoForType(MODEL_TYPES[byName]) : PHOTOS.panel;
}

export const PANEL_PHOTO = PHOTOS.panel;

const NODE_LABELS: Record<string, string> = {
  entrada: "Entrada",
  router: "Router",
  agente_manual: "Agente del manual",
  agente_historial: "Agente del historial",
  fuera_de_tema: "Fuera de tema",
  sintesis: "Síntesis",
  agente_ordenes: "Agente de órdenes",
  aprobacion: "Aprobación humana",
  revision_salida: "Revisión de salida",
};

const TOOL_LABELS: Record<string, string> = {
  buscar_manual: "Buscar en manuales",
  describir_historial: "Leer esquema del historial",
  consultar_historial: "Consultar historial (SQL)",
  riesgo_de_falla: "Estimar riesgo de falla",
  crear_borrador_orden: "Crear orden en borrador",
  proponer_orden: "Proponer orden",
};

export function nodeLabel(name: string): string {
  return NODE_LABELS[name] ?? name;
}

export function toolLabel(name: string): string {
  return TOOL_LABELS[name] ?? name;
}

export const PRIORITY_LABELS = { baja: "Baja", media: "Media", alta: "Alta", critica: "Crítica" } as const;
export const ORDER_TYPE_LABELS = { correctiva: "Correctiva", preventiva: "Preventiva", predictiva: "Predictiva" } as const;
export const ORDER_STATE_LABELS = { borrador: "Borrador", confirmada: "Confirmada", descartada: "Descartada" } as const;
export const SEVERITY_LABELS = { baja: "Baja", media: "Media", alta: "Alta" } as const;
export const EVENT_STATE_LABELS = {
  recibido: "Recibido",
  procesando: "Procesando",
  borrador_creado: "Borrador creado",
  sin_accion: "Sin acción",
  error: "Error",
} as const;
export const DELIVERY_STATE_LABELS = { pendiente: "Pendiente", entregada: "Entregada", fallida: "Fallida" } as const;

/** Mensaje claro para los errores del agente que llegan en el stream. */
export function agentErrorText(code: string, message: string): string {
  if (code === "sin_creditos") return "La cuenta de Anthropic no tiene créditos. Agrega saldo en console.anthropic.com y vuelve a intentar.";
  if (code === "saturado") return "Claude está saturado o no disponible por ahora. Intenta en unos minutos.";
  if (code === "clave_invalida") return "La clave de Anthropic no es válida. Revisa ANTHROPIC_API_KEY en el .env del backend.";
  return message;
}

// Riesgo de falla (fase 12)
export const RISK_LEVEL_LABELS: Record<"bajo" | "medio" | "alto", string> = {
  bajo: "Bajo",
  medio: "Medio",
  alto: "Alto",
};
