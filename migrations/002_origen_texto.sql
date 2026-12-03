-- 002: de dónde salió el texto de cada página del manual.
-- 'pdf' = extraído del PDF (fase 1); 'ocr' = transcrito de la imagen con la visión de Claude.
alter table paginas_manual
    add column origen_texto text not null default 'pdf'
    check (origen_texto in ('pdf', 'ocr'));
