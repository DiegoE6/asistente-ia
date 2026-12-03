-- 004: memoria del agente (conversaciones y mensajes) y órdenes de trabajo en borrador.

-- Una conversación queda atada a la base (fuente) con la que empezó.
create table conversaciones (
    id uuid primary key default gen_random_uuid(),
    fuente_id uuid references fuentes_datos (id) on delete set null,
    prompt_version text not null,
    creado_en timestamptz not null default now()
);

-- Un mensaje de la API de Anthropic por fila, tal como se mandó o se recibió (incluidos los
-- bloques thinking, tool_use y tool_result), para poder reconstruir el historial.
create table mensajes (
    id bigint generated always as identity primary key,
    conversacion_id uuid not null references conversaciones (id) on delete cascade,
    orden integer not null,
    rol text not null check (rol in ('user', 'assistant')),
    contenido jsonb not null,
    uso jsonb,  -- tokens y costo de la llamada que produjo este mensaje (solo assistant)
    creado_en timestamptz not null default now(),
    unique (conversacion_id, orden)
);

-- Órdenes que propone el agente. Solo una persona las confirma o descarta; confirmar solo
-- cambia el estado aquí (no se escribe en la base de la planta).
create table ordenes_borrador (
    id uuid primary key default gen_random_uuid(),
    conversacion_id uuid references conversaciones (id) on delete set null,
    fuente_id uuid references fuentes_datos (id) on delete set null,
    equipo_codigo text not null,
    equipo_verificado boolean not null,  -- false: la base no tiene dónde validar el código
    tipo text not null check (tipo in ('correctiva', 'preventiva', 'predictiva')),
    descripcion text not null,
    prioridad text not null check (prioridad in ('baja', 'media', 'alta', 'critica')),
    codigo_alarma text,
    justificacion text not null,
    estado text not null default 'borrador'
        check (estado in ('borrador', 'confirmada', 'descartada')),
    creado_en timestamptz not null default now(),
    resuelto_en timestamptz,
    resuelto_por text
);

create index ordenes_borrador_estado_idx on ordenes_borrador (estado, creado_en desc);
