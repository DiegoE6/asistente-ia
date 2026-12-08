// Tipos del contrato con la API (app/routers/*). Los nombres de campo vienen del backend, en español.

export type Version = "v1" | "v2";

// ---------------------------------------------------------------- recursos

export interface Source {
  id: string;
  nombre: string;
  tipo: "ejemplo" | "subida";
  formato_original: "sqlite" | "csv" | "xlsx";
  tamano_bytes: number;
  num_tablas: number;
  creado_en: string;
}

export interface TableSchema {
  nombre: string;
  columnas: { nombre: string; tipo: string }[];
  num_filas: number;
  muestra: Record<string, unknown>[];
}

export interface SourceSchema {
  fuente_id: string;
  nombre: string;
  tablas: TableSchema[];
}

export interface Equipment {
  codigo: string;
  nombre: string | null;
  tipo: string | null;
  modelo: string | null;
  linea: string | null;
  area: string | null;
}

export interface Manual {
  id: string;
  nombre_archivo: string;
  equipo_modelo: string | null;
  idioma: string | null;
  num_paginas: number;
  paginas_sin_texto: number;
  creado_en: string;
}

export interface ManualPage {
  manual_id: string;
  numero_pagina: number;
  texto: string;
  requiere_ocr: boolean;
  origen_texto: "pdf" | "ocr";
}

export interface Usage {
  modelo: string;
  tokens_entrada: number;
  tokens_salida: number;
  costo_usd: number;
  tokens_cache_escritura?: number;
  tokens_cache_lectura?: number;
}

export interface OcrResult {
  manual_id: string;
  paginas_procesadas: number[];
  paginas_pendientes: number;
  prompt_version: string;
  uso: Usage;
  error: string | null;
  fragmentos_indexados: number | null;
}

export type OrderType = "correctiva" | "preventiva" | "predictiva";
export type Priority = "baja" | "media" | "alta" | "critica";
export type OrderState = "borrador" | "confirmada" | "descartada";

export interface DraftOrder {
  id: string;
  conversacion_id: string | null;
  fuente_id: string | null;
  equipo_codigo: string;
  equipo_verificado: boolean;
  tipo: OrderType;
  descripcion: string;
  prioridad: Priority;
  codigo_alarma: string | null;
  justificacion: string;
  estado: OrderState;
  creado_en: string;
  resuelto_en: string | null;
  resuelto_por: string | null;
  comentario?: string | null;
  /** Fase 10: quién la propuso. Las de alarma traen el evento de origen y sus lecturas. */
  origen?: OrderOrigin;
  evento_id?: string | null;
  alarma?: AlarmInfo | null;
}

export type OrderOrigin = "agente" | "alarma_automatica";

/** Lecturas del sensor que manda el sistema de la planta con la alarma. */
export type Readings = Partial<Record<"vibracion_mm_s" | "temperatura_c" | "presion_bar" | "corriente_a", number>>;

export interface AlarmInfo {
  severidad: Severity;
  ocurrio_en: string;
  lecturas: Readings;
  /** Cuántos eventos quedaron ligados a este borrador (anti-ruido). */
  eventos: number;
}

export type Severity = "baja" | "media" | "alta";
export type EventState = "recibido" | "procesando" | "borrador_creado" | "sin_accion" | "error";

/** Evento de alarma recibido por el webhook (`GET /v1/eventos`). */
export interface AlarmEvent {
  id: string;
  evento_id: string;
  equipo_codigo: string;
  codigo_alarma: string;
  severidad: Severity;
  ocurrio_en: string;
  lecturas: Readings;
  fuente_id: string | null;
  estado: EventState;
  motivo: string | null;
  usa_ia: boolean;
  borrador_id: string | null;
  conversacion_id: string | null;
  costo_usd: number;
  trace_id: string | null;
  recibido_en: string;
  procesado_en: string | null;
}

export type DeliveryState = "pendiente" | "entregada" | "fallida";

/** Notificación del webhook saliente (`GET /v1/entregas`). */
export interface Delivery {
  id: string;
  borrador_id: string | null;
  evento_id: string | null;
  url: string;
  formato: "json" | "slack";
  payload: Record<string, unknown>;
  estado: DeliveryState;
  intentos: number;
  max_intentos: number;
  proximo_intento_en: string;
  ultimo_codigo: number | null;
  ultimo_error: string | null;
  creado_en: string;
  entregado_en: string | null;
}

/** Orden propuesta por el agente de órdenes de v2, pausada hasta que una persona decida. */
export interface Proposal {
  id: string;
  conversacion_id: string;
  fuente_id: string;
  equipo_codigo: string;
  equipo_verificado: boolean;
  tipo: OrderType;
  descripcion: string;
  prioridad: Priority;
  codigo_alarma: string | null;
  justificacion: string;
  advertencias: string[];
}

export interface PendingApproval {
  conversacion_id: string;
  fuente_id: string | null;
  fuente_nombre: string | null;
  pregunta: string;
  creado_en: string;
  propuesta: Proposal;
}

export interface ConversationSummary {
  id: string;
  version: Version;
  fuente_id: string | null;
  fuente_nombre: string | null;
  primera_pregunta: string;
  creado_en: string;
  actualizado_en: string;
}

export interface StoredTurn {
  pregunta: string;
  respuesta: string | null;
  uso: { tokens_entrada: number; tokens_salida: number; costo_usd: number; trace_id?: string | null };
  creado_en: string | null;
}

export interface Health {
  status: "ok" | "degradado";
  app: string;
  database: string;
  ia: string;
  indice: string;
}

// ---------------------------------------------------------------- eventos SSE del agente

export type SubAgent = "manual" | "historial" | "ordenes";

export interface Citation {
  numero: number;
  manual: string;
  manual_id: string;
  pagina: number;
  seccion: string | null;
  fragmento_id: string;
  texto_citado: string;
}

export interface NodeUsage extends Usage {
  nodo: string;
  iteraciones?: number;
}

export interface Review {
  con_fuente: boolean;
  datos_concretos: boolean;
  numeros_revisados: number;
  numeros_verificados: number;
  numeros_no_verificados: string[];
  advertencias: string[];
}

export type StopReason =
  | "end_turn"
  | "esperando_aprobacion"
  | "presupuesto"
  | "error"
  | "max_iteraciones"
  | "max_tokens"
  | string;

// Riesgo de falla (fase 12): GET /v1/riesgo y evento SSE `riesgo` del agente v1.
export type RiskLevel = "bajo" | "medio" | "alto";

export interface EquipmentRisk {
  /** Lugar en el ranking de la planta (solo en el evento del chat). */
  lugar?: number;
  equipo: string;
  nombre: string;
  tipo?: string;
  criticidad?: string;
  probabilidad: number;
  nivel: RiskLevel;
  factores: string[];
}

/** Lo que manda el agente cuando usa riesgo_de_falla: la fuente de la estimación. */
export interface RiskEstimate {
  modelo: string;
  version: string;
  fecha_corte: string;
  horizonte_dias: number;
  aviso: string;
  /** Equipos en el ranking completo (solo en el evento del chat). */
  total_equipos?: number;
  equipos: EquipmentRisk[];
}

export interface MetricInterval {
  valor: number;
  ic95: [number, number];
}

export interface MethodMetrics {
  pr_auc: MetricInterval;
  roc_auc: number;
  precision_at_3: MetricInterval;
  umbral: number;
  precision: number;
  recall: number;
  brier: number | null;
}

export interface SplitInfo {
  desde: string;
  hasta: string;
  filas: number;
  positivos: number;
  tasa_positivos: number;
  fallas: number;
}

export interface LevelThreshold {
  umbral: number;
  precision_validacion: number;
  recall_validacion: number;
}

export interface RiskReport extends RiskEstimate {
  equipos: (EquipmentRisk & { tipo: string; criticidad: string })[];
  metricas: {
    pr_auc_prueba: MetricInterval;
    precision_at_3_prueba: MetricInterval;
    niveles: Record<"medio" | "alto", LevelThreshold>;
    comparacion_prueba: Record<string, MethodMetrics>;
    division: Record<"entrenamiento" | "validacion" | "prueba", SplitInfo>;
    brier_referencia_constante: number;
  };
}

/** Cada evento del stream, con el nombre del evento como discriminante. */
export type AgentEvent =
  | { event: "herramienta"; data: { id: string; nombre: string; entrada: Record<string, unknown>; agente?: SubAgent } }
  | { event: "resultado"; data: { id: string; nombre: string; resumen: string; error: boolean; agente?: SubAgent } }
  | {
      event: "sql";
      data: {
        consulta: string;
        proposito: string;
        filas?: number;
        truncado?: boolean;
        columnas?: string[];
        muestra?: unknown[][];
        error?: string;
        agente?: SubAgent;
      };
    }
  | { event: "borrador"; data: DraftOrder & { advertencias: string[] } }
  | { event: "riesgo"; data: RiskEstimate }
  | { event: "filtro_manual"; data: { nota: string } }
  | { event: "texto"; data: { texto: string } }
  | { event: "citas"; data: { citas: Citation[] } }
  | {
      event: "uso";
      data: {
        uso: Usage;
        iteraciones: number;
        conversacion_id: string;
        prompt_version: string;
        stop_reason: StopReason;
        turnos_recortados?: number;
        por_nodo?: NodeUsage[];
        trace_id?: string | null;
        modelos?: string[];
      };
    }
  | { event: "error"; data: { codigo: string; mensaje: string } }
  | { event: "nodo"; data: { nodo: string; fase: "inicio" | "fin" | "pausa"; ms?: number } }
  | {
      event: "ruta";
      data: { intenciones: string[]; equipo_codigo: string | null; fuera_de_tema: boolean; pide_orden: boolean };
    }
  | { event: "aprobacion_requerida"; data: { conversacion_id: string; propuesta: Proposal } }
  | { event: "revision"; data: Review };

export type AgentEventName = AgentEvent["event"];

// Métricas (fase 8): GET /v1/metricas
export interface MetricsSummary {
  preguntas: number;
  llamadas: number;
  costo_usd: number;
  costo_por_pregunta_usd: number;
  latencia_p50_ms: number | null;
  latencia_p95_ms: number | null;
  cache_lectura_pct: number;
  errores: number;
}

export interface MetricsDay {
  dia: string;
  preguntas: number;
  costo_usd: number;
  latencia_p95_ms: number | null;
}

export interface MetricsGroup {
  nombre: string;
  preguntas: number;
  llamadas: number;
  costo_usd: number;
}

export interface MetricsIterations {
  trace_id: string;
  endpoint: string;
  pregunta: string | null;
  iteraciones: number;
  llamadas: number;
  costo_usd: number;
  creado_en: string;
}

export interface MetricsNegative {
  trace_id: string;
  comentario: string | null;
  pregunta: string | null;
  actualizado_en: string;
}

export interface Metrics {
  dias: number;
  resumen: MetricsSummary;
  por_dia: MetricsDay[];
  por_modelo: MetricsGroup[];
  por_endpoint: MetricsGroup[];
  mas_iteraciones: MetricsIterations[];
  feedback: { positivos: number; negativos: number; ultimos_negativos: MetricsNegative[] };
}
