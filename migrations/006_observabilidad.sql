-- 006: observabilidad (fase 8).

-- Una fila por llamada a Claude: quién la hizo (endpoint y nodo), con qué modelo y prompt,
-- tokens (incluida la caché), costo, latencia y error. Se escribe en segundo plano: la
-- respuesta al usuario nunca espera a esta tabla. `pregunta` va recortada a 200 caracteres y
-- se puede apagar con BITACORA_GUARDAR_PREGUNTA=false (privacidad). Se borra a los 90 días
-- con `scripts/retencion.py`.
create table bitacora_llm (
    id bigserial primary key,
    trace_id text not null,
    conversacion_id uuid,
    endpoint text not null,
    nodo text not null,
    modelo text not null,
    prompt_version text,
    tokens_entrada integer not null default 0,
    tokens_salida integer not null default 0,
    cache_escritura integer not null default 0,
    cache_lectura integer not null default 0,
    costo_usd numeric(12, 6) not null default 0,
    latencia_ms integer not null,
    iteracion integer,
    stop_reason text,
    error text,
    pregunta text,
    creado_en timestamptz not null default now()
);
create index bitacora_llm_creado_en on bitacora_llm (creado_en);
create index bitacora_llm_trace_id on bitacora_llm (trace_id);

-- Un voto 👍/👎 por respuesta (por trace id); si la persona vuelve a votar, se reemplaza.
create table feedback (
    trace_id text primary key,
    conversacion_id uuid,
    valor smallint not null check (valor in (-1, 1)),
    comentario text,
    creado_en timestamptz not null default now(),
    actualizado_en timestamptz not null default now()
);
create index feedback_creado_en on feedback (creado_en);
