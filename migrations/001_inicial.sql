-- 001: tablas de la app para las fuentes de datos (bases) y los manuales.

-- pgvector se usa en la fase 3 (embeddings); aquí solo se activa la extensión.
create extension if not exists vector;

-- Bases de historial de planta: la de ejemplo o las que sube el usuario.
-- El archivo real es un SQLite en DATA_DIR; ruta_archivo es relativa a DATA_DIR.
create table fuentes_datos (
    id uuid primary key default gen_random_uuid(),
    nombre text not null,
    tipo text not null check (tipo in ('ejemplo', 'subida')),
    formato_original text not null check (formato_original in ('sqlite', 'csv', 'xlsx')),
    ruta_archivo text not null unique,
    tamano_bytes bigint not null,
    num_tablas integer not null,
    creado_en timestamptz not null default now()
);

-- Manuales de equipos (PDF). ruta_archivo es relativa a DATA_DIR.
create table manuales (
    id uuid primary key default gen_random_uuid(),
    nombre_archivo text not null,
    equipo_modelo text,
    idioma text,
    num_paginas integer not null,
    paginas_sin_texto integer not null default 0,
    ruta_archivo text not null unique,
    creado_en timestamptz not null default now()
);

-- Texto extraído de cada página. requiere_ocr = la página casi no tiene texto seleccionable
-- (probablemente es una imagen escaneada); el OCR se hace en la fase 2.
create table paginas_manual (
    manual_id uuid not null references manuales (id) on delete cascade,
    numero_pagina integer not null,
    texto text not null,
    requiere_ocr boolean not null default false,
    primary key (manual_id, numero_pagina)
);
