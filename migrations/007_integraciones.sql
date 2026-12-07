-- 007: integraciones (fase 10): eventos de alarma por webhook, entregas del webhook saliente,
-- API keys y rate limiting.

-- Un evento por alarma recibida del SCADA. `evento_id` es el id que manda el emisor: UNIQUE
-- para la idempotencia (el mismo evento dos veces se procesa una sola vez). La tabla también es
-- la cola de trabajo: el hilo de integraciones toma los `recibido` con FOR UPDATE SKIP LOCKED.
create table eventos_alarma (
    id uuid primary key default gen_random_uuid(),
    evento_id text not null unique,
    cuerpo_sha256 text not null,  -- mismo evento_id con otro cuerpo -> 409
    equipo_codigo text not null,
    codigo_alarma text not null,
    severidad text not null check (severidad in ('baja', 'media', 'alta')),
    ocurrio_en timestamptz not null,
    lecturas jsonb not null default '{}',
    fuente_id uuid references fuentes_datos (id) on delete set null,
    estado text not null default 'recibido'
        check (estado in ('recibido', 'procesando', 'borrador_creado', 'sin_accion', 'error')),
    motivo text,
    usa_ia boolean not null default false,
    borrador_id uuid references ordenes_borrador (id) on delete set null,
    conversacion_id uuid references conversaciones (id) on delete set null,
    costo_usd numeric(12, 6) not null default 0,
    trace_id text,
    recibido_en timestamptz not null default now(),
    procesado_en timestamptz
);
create index eventos_alarma_estado_idx on eventos_alarma (estado, recibido_en);
create index eventos_alarma_recibido_idx on eventos_alarma (recibido_en desc);
create index eventos_alarma_borrador_idx on eventos_alarma (borrador_id);
create index eventos_alarma_conversacion_idx on eventos_alarma (conversacion_id);

-- De dónde salió cada borrador: el agente (a pedido de una persona) o una alarma automática.
alter table ordenes_borrador
    add column origen text not null default 'agente'
        check (origen in ('agente', 'alarma_automatica')),
    add column evento_id uuid references eventos_alarma (id) on delete set null;
create index ordenes_borrador_antiruido_idx
    on ordenes_borrador (equipo_codigo, codigo_alarma, creado_en desc)
    where estado = 'borrador';

-- Notificaciones del webhook saliente. Se reintentan con backoff exponencial; al agotar los
-- intentos quedan `fallida` (dead letter) y se pueden reintentar desde la interfaz.
create table entregas_webhook (
    id uuid primary key default gen_random_uuid(),
    borrador_id uuid references ordenes_borrador (id) on delete set null,
    evento_id uuid references eventos_alarma (id) on delete set null,
    url text not null,
    formato text not null check (formato in ('json', 'slack')),
    payload jsonb not null,
    estado text not null default 'pendiente'
        check (estado in ('pendiente', 'entregada', 'fallida')),
    intentos integer not null default 0,
    max_intentos integer not null,
    proximo_intento_en timestamptz not null default now(),
    ultimo_codigo integer,
    ultimo_error text,
    creado_en timestamptz not null default now(),
    entregado_en timestamptz
);
create index entregas_webhook_pendientes_idx
    on entregas_webhook (proximo_intento_en) where estado = 'pendiente';
create index entregas_webhook_creado_idx on entregas_webhook (creado_en desc);

-- Un registro por intento de entrega: código HTTP, error y latencia.
create table entregas_intentos (
    id bigint generated always as identity primary key,
    entrega_id uuid not null references entregas_webhook (id) on delete cascade,
    intento integer not null,
    codigo integer,
    error text,
    latencia_ms integer not null,
    creado_en timestamptz not null default now()
);
create index entregas_intentos_entrega_idx on entregas_intentos (entrega_id, id);

-- API keys para integraciones. Solo se guarda el SHA-256 de la key, nunca la key en claro;
-- el prefijo sirve para reconocerla en listados.
create table api_keys (
    id uuid primary key default gen_random_uuid(),
    nombre text not null,
    prefijo text not null unique,
    hash text not null unique,
    permisos text[] not null
        check (cardinality(permisos) > 0
               and permisos <@ array['lectura', 'agente', 'webhooks', 'admin']),
    creada_en timestamptz not null default now(),
    ultimo_uso_en timestamptz,
    revocada_en timestamptz
);

-- Rate limiting (GCRA): una fila por cliente y grupo de endpoints con su "theoretical arrival
-- time" (TAT). Vive en Postgres para que el límite sea el mismo con varios procesos.
create table limites_tasa (
    clave text primary key,
    tat timestamptz not null
);
