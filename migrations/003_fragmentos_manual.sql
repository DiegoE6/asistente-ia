-- 003: fragmentos de los manuales para la búsqueda (RAG).
-- Cada fragmento pertenece a una sola página, para que la cita de página sea exacta.

create table fragmentos_manual (
    id uuid primary key default gen_random_uuid(),
    manual_id uuid not null references manuales (id) on delete cascade,
    numero_pagina integer not null,
    seccion text,                      -- título más cercano, p. ej. "6.3 E-214 - Main motor..."
    texto text not null,
    tokens integer not null,           -- aproximado: caracteres / 4
    modelo_embedding text not null,    -- si cambia el modelo, el manual se reindexa al arrancar
    embedding vector(768) not null,
    -- Búsqueda de texto con la configuración 'simple' (sin raíces del inglés ni palabras vacías).
    -- El parser de Postgres parte "E-214" en 'e' y '-214', así que también se indexa una copia
    -- con los guiones entre letras y números quitados: "E-214" -> 'e214', "6316-C3" -> '6316c3'.
    busqueda tsvector generated always as (
        to_tsvector('simple', coalesce(seccion, '') || ' ' || texto)
        || to_tsvector(
            'simple',
            regexp_replace(coalesce(seccion, '') || ' ' || texto,
                           '([[:alnum:]])-(?=[[:alnum:]])', '\1', 'g')
        )
    ) stored
);

create index fragmentos_manual_manual_idx on fragmentos_manual (manual_id);
-- HNSW: índice de vecinos cercanos aproximado; vector_cosine_ops = distancia coseno (<=>).
create index fragmentos_manual_embedding_idx
    on fragmentos_manual using hnsw (embedding vector_cosine_ops);
create index fragmentos_manual_busqueda_idx on fragmentos_manual using gin (busqueda);
