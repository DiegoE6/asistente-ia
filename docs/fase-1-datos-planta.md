# Fase 1 — Datos de la planta

## Qué se hizo

Las dos fuentes de información del copiloto quedaron listas, **todavía sin IA**:

1. **Historial de la planta** (bases de datos): la planta de ejemplo o una base que suba el
   usuario en SQLite, CSV o Excel. Todo se guarda como un archivo SQLite en `DATA_DIR` y se lee
   siempre en modo solo lectura.
2. **Manuales de los equipos** (PDF): se guardan y se extrae el texto de cada página. Las páginas
   que casi no tienen texto (imágenes o escaneos) quedan marcadas con `requiere_ocr`.

Piezas:

- **Migraciones** (`migrations/001_inicial.sql` + `app/migrations.py`): crean `fuentes_datos`,
  `manuales` y `paginas_manual`, y activan pgvector para la fase 3. Se aplican solas al arrancar.
- **Planta de ejemplo** (`scripts/generar_planta_ejemplo.py` → `data/ejemplo/planta.sqlite`):
  15 equipos, 16 alarmas, 10 técnicos, 60 refacciones y 580 órdenes de trabajo en dos años, con
  patrones puestos a propósito (ver `data/ejemplo/README.md`).
- **Manuales de ejemplo** (`scripts/generar_manuales_ejemplo.py` → `data/ejemplo/manuales/`):
  extrusora HX-90, inyectora HM-250 y compresor HC-55 de la marca inventada Halverd, en inglés,
  de 11 a 12 páginas cada uno. La página 10 del manual de la extrusora es solo imagen.
- **Endpoints** `/v1/fuentes` y `/v1/manuales` (subir, listar, ver esquema o página, borrar).
- **Carga automática**: al arrancar se registran la planta y los manuales de ejemplo si faltan.
- **40 pruebas** que no necesitan Postgres.

```
app/
  migrations.py     aplica migrations/*.sql al arrancar
  examples.py       registra la planta y los manuales de ejemplo
  dependencies.py   settings y repositorios como dependencias de FastAPI
  uploads.py        límite de tamaño y errores de archivos subidos
  sources/          conversión a SQLite, lectura en solo lectura, repositorio en Postgres
  manuals/          extracción de texto de PDF, repositorio en Postgres
  routers/          sources.py y manuals.py (solo endpoints)
scripts/            generadores de datos de ejemplo + catálogo compartido
migrations/         SQL numerado
data/ejemplo/       planta.sqlite, manuales/*.pdf y README con los patrones (sí van al repo)
```

## Conceptos nuevos

- **`lifespan` de FastAPI** (`app/main.py`): una función que envuelve la vida de la app. Lo que
  está antes del `yield` corre una vez al arrancar (aquí: migraciones y datos de ejemplo); lo de
  después, al apagar. Reemplaza a los antiguos eventos `startup`/`shutdown`.
- **Dependencias con `Depends`**: los endpoints piden `SettingsDep` y `SourceRepoDep` en vez de
  crearlos. En las pruebas, `app.dependency_overrides` los cambia por versiones en memoria
  (`tests/fakes.py`), así que no hace falta Postgres.
- **`Annotated[Tipo, Depends(...)]`**: une el tipo con la forma de obtener el valor; así se
  escribe una vez (`SourceRepoDep`) y se reutiliza en todos los endpoints.
- **SQLite en solo lectura** (`file:...?mode=ro` con `uri=True`): SQLite rechaza cualquier
  escritura con "attempt to write a readonly database", aunque el SQL sea un INSERT o un DROP.

## Decisiones

- **Rutas relativas a `DATA_DIR`** en `ruta_archivo` (`fuentes/<uuid>.sqlite`,
  `ejemplo/planta.sqlite`). Así sirven igual en tu máquina (`data/`) y en Docker (`/app/data`)
  con la misma base de Postgres. La ruta es interna: no sale en las respuestas de la API.
- **El nombre original nunca se usa como ruta**: el archivo se guarda como `<uuid>.sqlite` o
  `<uuid>.pdf`; el nombre original solo se guarda como texto.
- **SQLite subido se copia tal cual** (no se renombran sus tablas); solo CSV y Excel se
  normalizan a snake_case. Si la base viene en modo WAL, se cambia ese indicador en nuestra copia
  para poder abrirla en solo lectura; los datos no cambian.
- **Inferencia de tipos**: una columna es INTEGER si todos sus valores son enteros, REAL si son
  números, y TEXT en otro caso. Los códigos con ceros a la izquierda (`007`) se quedan como texto.
  Las fechas (`18/03/2025`, fechas de Excel) se guardan como texto ISO (`2025-03-18`). En CSV con
  `;` se acepta la coma decimal (`12,5`).
- **`tamano_bytes`** es el tamaño del SQLite guardado, no el del archivo original.
- **Escritura atómica**: la conversión escribe un archivo temporal y lo renombra al final; si
  falla a la mitad no queda un archivo incompleto. Si falla el registro en Postgres, se borra
  el archivo para no dejar huérfanos.
- **Manuales de ejemplo al borrarlos**: se quita el registro, pero el PDF no se borra del disco
  (vive en el repo); vuelve a cargarse la próxima vez que arranque la app.
- **Si Postgres no responde al arrancar**, la app arranca igual: `/health` dice "degradado" y
  el log explica el error.
- **Una página "requiere OCR"** si tiene menos de 20 caracteres sin contar espacios.
- **Planta generada con `random.Random(42)`** (un generador propio con semilla fija, equivalente
  a `random.seed(42)` pero sin afectar el `random` global). Los dos generadores comparten
  `scripts/catalogo_ejemplo.py` para que las alarmas y números de parte coincidan.
- **`.gitattributes`** marca PDF, SQLite y Excel como binarios: con `core.autocrlf=true` en
  Windows, git trataba los PDF de ejemplo como texto y los habría corrompido al hacer checkout.
- **`pymupdf` 2.x** trae consigo dependencias pesadas (numpy, onnxruntime, pymupdf4llm) para
  análisis de layout. No las usamos todavía; se aceptan porque son parte de la versión actual.

## Escrituras que agrega esta fase

Ninguna toca el historial de la planta ya guardado. No hay ningún UPDATE.

| Dónde | Operación | Tabla |
|---|---|---|
| `app/migrations.py` | INSERT | `schema_migrations` (Postgres) |
| `SourceRepository.create` | INSERT | `fuentes_datos` (Postgres) |
| `SourceRepository.delete` | DELETE | `fuentes_datos` (Postgres) |
| `ManualRepository.create` | INSERT | `manuales` y `paginas_manual` (Postgres) |
| `ManualRepository.delete` | DELETE | `manuales` (Postgres; `paginas_manual` se borra en cascada) |
| `app/sources/convert.py` `_write_tables` | CREATE TABLE + INSERT | El SQLite **nuevo** que la app crea al convertir un CSV o Excel subido, antes de registrarlo |
| `scripts/generar_planta_ejemplo.py` | CREATE TABLE + INSERT | El `planta.sqlite` que genera el script (no corre dentro de la app) |

## Cómo probarlo

1. `docker compose up -d db` y `uv sync`.
2. `uv run fastapi dev app/main.py`. Al arrancar se crean las tablas y se cargan los datos de
   ejemplo.
3. Abre http://localhost:8000/docs.
4. **`GET /v1/fuentes`** → "Try it out" → "Execute". Aparece la planta de ejemplo (tipo
   `ejemplo`, 6 tablas). Copia su `id`.
5. **`GET /v1/fuentes/{source_id}/esquema`** con ese id: verás las 6 tablas, sus columnas con
   tipo, el número de filas (580 órdenes de trabajo) y 5 filas de muestra.
6. **`DELETE /v1/fuentes/{source_id}`** con ese id → 409 "La planta de ejemplo no se puede borrar".
7. **`POST /v1/fuentes`**: sube un CSV o Excel tuyo. Revisa su esquema: nombres en snake_case
   sin acentos y tipos inferidos. Después bórralo con `DELETE` → 204.
8. **`GET /v1/manuales`**: los 3 manuales; el de la extrusora (HX-90) tiene `paginas_sin_texto: 1`.
9. **`GET /v1/manuales/{manual_id}/paginas/{numero_pagina}`** con el manual HX-90:
   - página 6 → tabla de códigos de alarma (busca E-214);
   - página 8 → troubleshooting de E-214 (qué revisar primero);
   - página 10 → `texto` vacío y `requiere_ocr: true` (es la figura).
10. **`POST /v1/manuales`**: sube cualquier PDF (opcional: `equipo_modelo`, `idioma`) y lee sus
    páginas. Un archivo que no es PDF da 400; uno de más de `MAX_UPLOAD_MB` da 413.
11. `uv run pytest`: 40 pruebas en verde.

Para regenerar los datos de ejemplo:

```bash
uv run python -m scripts.generar_planta_ejemplo
uv run python -m scripts.generar_manuales_ejemplo
```

## Pendientes para fases siguientes

- OCR de las páginas con `requiere_ocr` usando la visión de Claude (fase 2).
- pymupdf extrae el pie de página al inicio del texto de cada página; habrá que limpiarlo al
  hacer los chunks del RAG (fase 3).
