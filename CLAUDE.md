# asistente-ia

Asistente que responde preguntas en español sobre **la base de datos que el usuario sube**
(SQLite, CSV o Excel). Un agente con Claude revisa el esquema, escribe una consulta SQL de
**solo lectura**, la ejecuta y explica el resultado mostrando la consulta que usó.

Es proyecto de portafolio para vacantes de AI Engineer: LLM APIs, tool calling, RAG, evals y
observabilidad, en Python.

## Forma de trabajar

- Responde, comenta y documenta en español. Nombres de variables, funciones y archivos en inglés.
- El plan completo está en `docs/00-plan-general.md`. Trabajar **una fase a la vez**; no adelantar
  fases ni agregar funciones fuera del plan sin que yo lo pida.
- Al cerrar cada fase, documentarla en `docs/fase-N-nombre.md`: qué se hizo, decisiones y cómo probarlo.
- Al depurar, cambios mínimos: solo lo estrictamente necesario. No refactorices de paso.
- No agregues dependencias sin decirlo y justificarlo.
- Estoy aprendiendo Python: cuando uses algo que no sea básico, explícalo en 2-3 líneas.
- Antes de hacer commit: `uv run ruff check .`, `uv run ruff format --check .` y `uv run pytest`.

## Stack

- Python 3.12+, dependencias con **uv** (`pyproject.toml` + `uv.lock`).
- **FastAPI** + Uvicorn. Configuración con `pydantic-settings` leyendo `.env`.
- **Anthropic SDK** (`anthropic`). Modelo por defecto `claude-haiku-5-5`, configurable con `ANTHROPIC_MODEL`.
- **Postgres + pgvector** (Docker) para datos de la app y embeddings.
- Las bases que sube el usuario se guardan como archivos SQLite en `DATA_DIR`.
- Pruebas con **pytest**, lint y formato con **ruff**, CI en GitHub Actions.

## Reglas que no se rompen

- **Solo lectura sobre los datos del usuario.** El agente nunca ejecuta INSERT, UPDATE, DELETE,
  DDL ni PRAGMA que escriba. Se valida en dos capas: el SQL se revisa antes de ejecutarse y la
  conexión SQLite se abre en modo `ro` (`file:...?mode=ro`). Si una capa falla, la otra lo detiene.
- Toda consulta del agente lleva límite de filas y tiempo máximo.
- Nada de secrets en el código ni en commits. `.env` está en `.gitignore`; `.env.example` lista
  las variables sin valores. La API key de Anthropic solo vive en `.env`.
- No se manda al modelo más datos de los necesarios: esquema y filas de muestra limitadas.
- Cada respuesta del asistente muestra la consulta SQL que usó.

## Estructura

```
app/
  main.py          crea la app FastAPI y registra los routers
  config.py        variables de entorno (Settings)
  db.py            conexión a Postgres
  routers/         endpoints, un archivo por tema
tests/             pytest, un archivo por router o módulo
docs/              plan general y una nota por fase
```

## Comandos

```bash
uv sync                          # instala dependencias
docker compose up -d db          # levanta Postgres + pgvector
uv run fastapi dev app/main.py   # servidor en http://localhost:8000 (docs en /docs)
uv run pytest                    # pruebas
uv run ruff check . && uv run ruff format .
docker compose up --build        # todo en Docker
```

## Estado actual

Fase 0 terminada. Siguiente: fase 1 (carga de datos).
