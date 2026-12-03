# Fase 1 — Datos de la planta

Lee antes: `CLAUDE.md`, `docs/00-plan-general.md` y `docs/fase-0-arranque.md`.
Trabaja directo en `main`, con commits pequeños, y sube al terminar (ver "Flujo de trabajo" en CLAUDE.md).

## Objetivo

Dejar listas las dos fuentes de información del copiloto, **todavía sin IA**:

1. **Historial de la planta** (base de datos): la planta de ejemplo o una base que suba el usuario.
2. **Manuales de los equipos** (PDF): guardados y con el texto extraído por página.

Al final debe poder verse, desde `/docs` de FastAPI, el esquema de cualquier base y el texto de
cualquier página de un manual.

## 1. Migraciones de Postgres (datos de la app)

- Carpeta `migrations/` con archivos SQL numerados (`001_inicial.sql`, ...).
- Al arrancar la app (lifespan de FastAPI) se aplican las que falten, registrándolas en una tabla
  `schema_migrations`. Implementación propia y simple; nada de Alembic por ahora.
  Explica en 2-3 líneas qué es el `lifespan` de FastAPI.
- `001_inicial.sql` crea:
  - `fuentes_datos`: id uuid, nombre, tipo (`ejemplo` | `subida`), formato_original
    (`sqlite` | `csv` | `xlsx`), ruta_archivo, tamano_bytes, num_tablas, creado_en.
  - `manuales`: id uuid, nombre_archivo, equipo_modelo (texto opcional), idioma, num_paginas,
    paginas_sin_texto, ruta_archivo, creado_en.
  - `paginas_manual`: manual_id (FK con `on delete cascade`), numero_pagina, texto,
    requiere_ocr (bool). Llave primaria (manual_id, numero_pagina).
  - Activa `create extension if not exists vector;` para la fase 3, sin crear columnas de
    embeddings todavía.

## 2. Planta de ejemplo (datos ficticios)

Script `scripts/generar_planta_ejemplo.py` que crea `data/ejemplo/planta.sqlite` con datos
realistas de una planta de plásticos en Monterrey, con una semilla fija (`random.seed(42)`) para
que siempre salga igual:

- `equipos` (~15): codigo (EX-01..EX-04 extrusoras, IN-01..IN-04 inyectoras, CO-01/02
  compresores, CH-01 chiller, BA-01 banda transportadora, etc.), nombre, tipo, marca, modelo,
  linea, area, fecha_instalacion, criticidad (A/B/C).
- `catalogo_alarmas`: codigo (E-214, E-101...), modelo de equipo, descripcion, severidad.
- `ordenes_trabajo` (~600 en 2 años): folio, equipo, tipo (correctiva | preventiva | predictiva),
  descripcion, codigo_alarma (nullable), tecnico, fecha_apertura, fecha_cierre, estado,
  horas_paro, causa_raiz, solucion.
- `refacciones` (~60): numero_parte, descripcion, costo_unitario_mxn, stock.
- `consumo_refacciones`: folio de orden, numero_parte, cantidad.
- `tecnicos` (~10) con turno.

Que tenga **patrones** que luego el agente pueda descubrir y las evals puedan verificar, por
ejemplo: EX-03 falla mucho más que las otras extrusoras por la alarma E-214 (rodamiento del
motor principal); los compresores fallan más en verano; un técnico cierra órdenes más rápido.
Documenta esos patrones en `data/ejemplo/README.md`. Todo `data/ejemplo/` (README, `planta.sqlite`
y los PDF generados) **sí se sube al repo**, para que cualquiera pueda probar el proyecto sin correr
los scripts; lo que suben los usuarios (`data/fuentes/`, `data/manuales/`) queda fuera de git.

La planta de ejemplo se registra sola en `fuentes_datos` (tipo `ejemplo`) al arrancar si existe
el archivo y no está registrada.

## 3. Manuales de ejemplo (PDF generados)

Script `scripts/generar_manuales_ejemplo.py` que genera 3 manuales **ficticios en inglés**
(marca inventada, nada copiado de manuales reales) en `data/ejemplo/manuales/`:

- Extrusora (modelo de EX-01..04), inyectora y compresor.
- 8-15 páginas cada uno: especificaciones, seguridad (lockout/tagout), mantenimiento preventivo
  con frecuencias, **tabla de códigos de alarma** con causa y acción (incluye E-214 y los demás
  códigos del catálogo, consistentes con la base) y troubleshooting.
- Incluye **una página sin texto seleccionable** (imagen) en un manual, para probar la detección
  de páginas que requieren OCR.
- Al arrancar, los manuales de ejemplo se cargan solos si no están registrados.

## 4. Endpoints (prefijo `/v1`)

Historial (bases):
- `POST /v1/fuentes` — sube `.sqlite`/`.db`, `.csv` o `.xlsx`.
  - SQLite: validar encabezado `SQLite format 3`; copiar.
  - CSV: detectar separador (`,` o `;`) y codificación (UTF-8, si falla latin-1); una tabla.
  - Excel: cada hoja es una tabla.
  - Normalizar nombres de tablas y columnas a snake_case sin acentos; inferir tipos
    (INTEGER, REAL, TEXT; fechas como texto ISO).
  - Guardar como `DATA_DIR/fuentes/{uuid}.sqlite`. El nombre original nunca se usa como ruta.
- `GET /v1/fuentes` — lista.
- `GET /v1/fuentes/{id}/esquema` — tablas, columnas con tipo, número de filas y hasta 5 filas de
  muestra por tabla. Abrir SIEMPRE en modo solo lectura (`file:...?mode=ro`, `uri=True`).
- `DELETE /v1/fuentes/{id}` — borra archivo y registro. Las de tipo `ejemplo` no se pueden borrar (409).

Manuales:
- `POST /v1/manuales` — sube un PDF (validar que lo sea). Campos opcionales: equipo_modelo, idioma.
  Extrae el texto por página. Si una página casi no tiene texto, se guarda con `requiere_ocr = true`
  (el OCR con la visión de Claude se hace en la fase 2).
- `GET /v1/manuales` — lista con número de páginas y cuántas requieren OCR.
- `GET /v1/manuales/{id}/paginas/{n}` — texto de una página.
- `DELETE /v1/manuales/{id}`.

Para todo lo subido:
- Límite configurable `MAX_UPLOAD_MB` (default 50) → 413 si se pasa.
- Errores en español: formato no soportado, archivo vacío o corrupto, etc.
- Agrega `MAX_UPLOAD_MB` a `Settings` y a `.env.example`.

## 5. Organización del código

```
app/
  sources/      conversión a SQLite, lectura de esquema en solo lectura, repositorio en Postgres
  manuals/      extracción de texto de PDF, repositorio en Postgres
  migrations.py aplica migrations/*.sql
  routers/      sources.py y manuals.py (solo endpoints)
scripts/        generadores de datos de ejemplo
migrations/     SQL
```

Los repositorios reciben la conexión como dependencia, para poder reemplazarlos en las pruebas.

## 6. Dependencias permitidas

- `openpyxl` (leer Excel)
- `pymupdf` (extraer texto de PDF)
- `reportlab` solo en el grupo `dev` (generar los PDF de ejemplo)
- `python-multipart` si `fastapi[standard]` no lo trae ya

Nada de pandas en esta fase.

## 7. Pruebas (pytest, sin Postgres real)

- Subir SQLite, CSV con coma y con punto y coma y con acentos, Excel con 2 hojas.
- Archivo inválido, archivo vacío, archivo demasiado grande.
- Esquema de la planta de ejemplo: tablas esperadas y filas de muestra.
- **La conexión de solo lectura rechaza un INSERT.**
- PDF: extracción por página y detección de la página que requiere OCR.
- Borrar una fuente `ejemplo` devuelve 409.
- El generador de la planta es determinista (mismo resultado con la misma semilla).

## 8. Al terminar

1. `uv run ruff check .`, `uv run ruff format --check .` y `uv run pytest` en verde.
2. `docs/fase-1-datos-planta.md`: qué se hizo, decisiones, y cómo probarlo paso a paso desde
   `http://localhost:8000/docs`.
3. Marca la fase 1 como ✅ en `docs/00-plan-general.md`, actualiza "Estado actual" en
   `CLAUDE.md` y el estado en `docs/prompts/README.md`.
4. Commit y `git push` a `main`.
5. Resumen corto para mí:
   - archivos creados,
   - dependencias nuevas y por qué,
   - **cada INSERT, UPDATE o DELETE que agregaste** y sobre qué tabla,
   - qué debo probar yo y cómo.
