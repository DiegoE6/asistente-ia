# asistente-ia

**Copiloto de mantenimiento industrial.** Asistente para técnicos e ingenieros de planta que
responde usando los **manuales de los equipos** (RAG con cita a la página), el **historial de la
planta** (consultas SQL de solo lectura sobre la base que sube el usuario o la planta de ejemplo)
y puede **abrir órdenes de trabajo en borrador** que una persona confirma.

Es proyecto de portafolio para vacantes de AI Engineer en Nuevo León y EE. UU.: LLM APIs,
tool calling, RAG, multi-agente (LangGraph), evals, observabilidad, MCP y webhooks, en Python.
Qué piden las vacantes: `docs/investigacion-vacantes.md`.

## Flujo de trabajo (sin PRs)

- Te paso el prompt de cada fase en el chat (y queda guardado en `docs/prompts/`).
- **Primero el plan:** al recibir el prompt de una fase NO escribas código. Analiza el repo y
  preséntame un plan: archivos que vas a crear o cambiar, decisiones técnicas con su porqué,
  dependencias nuevas, cada INSERT/UPDATE/DELETE que vas a agregar, riesgos y dudas.
  Espera a que te diga **"adelante"** (o te pase ajustes).
- Con el "adelante", ejecuta la fase completa de principio a fin sin pedirme confirmación
  entre pasos.
- Se trabaja **directo en `main`**: no crees ramas ni PRs.
- Haz commits pequeños por paso lógico, con mensaje en español que diga qué y por qué.
- Antes de cada `git push`: `uv run ruff check .`, `uv run ruff format --check .` y
  `uv run pytest` deben pasar. Si algo falla, arréglalo antes de subir; nunca subas código roto.
- Nunca uses `--force`, `reset --hard` ni reescribas historial.
- Si el CI de GitHub falla después de un push, arréglalo en el siguiente commit.
- Nunca leas ni edites `.env`. Si falta una variable, dime cuál y para qué.

## Forma de trabajar

- Responde, comenta y documenta en español. Nombres de variables, funciones y archivos en inglés.
- El plan completo está en `docs/00-plan-general.md`. Trabajar **una fase a la vez**; no adelantar
  fases ni agregar funciones fuera del plan sin que yo lo pida.
- Al cerrar cada fase, documentarla en `docs/fase-N-nombre.md`: qué se hizo, decisiones y cómo probarlo.
- Al depurar, cambios mínimos: solo lo estrictamente necesario. No refactorices de paso.
- Solo agrega las dependencias que el prompt de la fase permite; cualquier otra, justifícala en
  el resumen final.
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

- **Solo lectura sobre el historial de la planta.** El agente nunca ejecuta INSERT, UPDATE, DELETE,
  DDL ni PRAGMA que escriba sobre esos datos. Las órdenes nuevas van a una tabla de borradores
  de la app y solo se confirman con una acción explícita de una persona (human-in-the-loop).
- Avisar en el resumen de cada fase cada INSERT, UPDATE o DELETE que se agregue al código,
  aunque sea sobre tablas de la app.
- La regla de solo lectura se valida en dos capas: el SQL se revisa antes de ejecutarse y la
  conexión SQLite se abre en modo `ro` (`file:...?mode=ro`). Si una capa falla, la otra lo detiene.
- Toda consulta del agente lleva límite de filas y tiempo máximo.
- Nada de secrets en el código ni en commits. `.env` está en `.gitignore`; `.env.example` lista
  las variables sin valores. La API key de Anthropic solo vive en `.env`.
- No se manda al modelo más datos de los necesarios: esquema, filas de muestra y fragmentos
  de manual limitados.
- Cada respuesta muestra su fuente: la consulta SQL usada y/o el manual y la página citados.
- Datos de ejemplo ficticios y manuales de dominio público o generados: nada confidencial.

## Estructura

```
app/
  main.py          crea la app FastAPI y registra los routers
  config.py        variables de entorno (Settings)
  db.py            conexión a Postgres
  migrations.py    aplica migrations/*.sql al arrancar (lifespan)
  examples.py      registra la planta y los manuales de ejemplo al arrancar
  dependencies.py  settings y repositorios como dependencias de FastAPI
  sources/         bases del usuario: conversión a SQLite, lectura en solo lectura, repositorio
  manuals/         manuales PDF: extracción de texto por página, OCR con visión, repositorio
  llm/             cliente de Claude, errores en español, costo, chat y reporte estructurado
  rag/             fragmentos, embeddings locales, búsqueda híbrida y respuestas con cita
  agent/           ciclo del agente, herramientas, SQL de solo lectura, memoria y borradores
  graph/           grafo multi-agente (LangGraph): estado, router, sub-agentes, síntesis,
                   aprobación, revisión de salida y checkpointer
  mcp/             servidor MCP (stdio y HTTP opcional): mismas herramientas, solo lectura
  integrations/    webhook de alarmas (firma HMAC, idempotencia), procesador en segundo plano
                   (anti-ruido, diagnóstico, borrador creado por el código), webhook saliente
                   con reintentos, API keys, rate limit GCRA y control de acceso global
  predictive/      riesgo de falla (fase 12): variables sin fuga, evaluación, carga segura
                   del modelo (SHA-256 + versión de scikit-learn) y predicción con factores;
                   artefactos riesgo_v1 en predictive/artefactos/
  observability/   trace id por petición, trazas OpenTelemetry, bitácora de llamadas a Claude,
                   feedback y métricas
  prompts/         system prompts versionados (nombre_v1.md)
  routers/         endpoints, un archivo por tema
web/               interfaz en Next.js (App Router, TypeScript, Tailwind): chat, órdenes,
                   eventos, manuales, fuentes y métricas; habla con la API por rewrites /api/*
                   (proxy.ts agrega X-API-Key desde API_KEY del servidor)
migrations/        SQL numerado (001_inicial.sql, ...)
deploy/            Caddyfile del modo producción (docker-compose.prod.yml en la raíz)
infra/terraform/   AWS (EC2, SG, Parameter Store, OIDC): validado, NO aplicado
scripts/           generadores de datos de ejemplo y evaluaciones (uv run python -m scripts.<nombre>)
  evals/           runner de evals: casos, métricas, juez, gasto, reporte, comparar y verificar
evals/             golden dataset (casos.jsonl), umbrales, calibración del juez y reportes;
                   resultados crudos y caché en evals/resultados/ (fuera de git)
data/ejemplo/      planta.sqlite y manuales de ejemplo (sí van al repo)
tests/             pytest, un archivo por router o módulo
docs/              plan general, una nota por fase, model card, IA responsable y guion del demo
```

## Comandos

```bash
uv sync                          # instala dependencias
docker compose up -d db          # levanta Postgres + pgvector
uv run fastapi dev app/main.py   # servidor en http://localhost:8000 (docs en /docs)
uv run pytest                    # pruebas (sin modelos, sin Claude, sin Postgres)
uv run pytest -m integration     # pruebas contra el Postgres real
uv run ruff check . && uv run ruff format .
docker compose up --build        # todo en Docker
cd web && npm run dev            # interfaz en http://localhost:3000 (API en :8000)
cd web && npm run lint && npm run typecheck && npm test && npm run build
docker compose --profile web up --build   # API + interfaz en Docker
docker compose --profile obs up -d phoenix # visor de trazas en http://localhost:6006
uv run python -m scripts.retencion --simular   # retención de bitácora y checkpoints
uv run python -m app.mcp         # servidor MCP por stdio (lo lanzan Claude Code/Desktop)
npx @modelcontextprotocol/inspector uv run python -m app.mcp   # probarlo a mano
uv run python -m scripts.evals.run --objetivo v1 --modelo haiku   # evals (cuesta dinero)
uv run python -m scripts.evals.verificar  # último reporte contra evals/umbrales.json
uv run python -m scripts.receptor_webhook             # receptor del webhook saliente (:9000)
uv run python -m scripts.simular_alarma --esperar     # alarma firmada E-214 en EX-03 (cuesta IA)
uv run python -m scripts.simular_alarma --escenario todos   # firma, timestamp, payload, inyección
uv run python -m scripts.api_keys crear --nombre X --permisos lectura,agente,admin
docker compose -f docker-compose.prod.yml --env-file .env.prod up -d --build   # modo producción
uv run python -m scripts.verificar_prod --usuario X   # comprueba que todo quedó cerrado
uv run python -m scripts.respaldo                     # pg_dump + archivos subidos
uv run python -m scripts.generar_sensores_ejemplo      # lecturas_sensores (después de generar_planta)
uv run python -m scripts.entrenar_riesgo              # reentrena riesgo_v1 y sus métricas
uv run python -m scripts.restaurar respaldos/<carpeta> --borrar-al-final   # prueba el respaldo
```

## Estado actual

Las 13 fases están terminadas. Fase 13 (`docs/fase-13-portafolio.md`):
- `README.md` (inglés) y `README.es.md`, con resultados medidos y enlazados. La referencia es
  `evals/reportes/2026-12-08-v1-haiku-fase-13.md`.
- `docs/ia-responsable.md` y `docs/responsible-ai.md`; guion del video en `docs/demo.md` (falta
  grabarlo y poner `VIDEO_URL`); licencia MIT.
- `buscar_manual` filtra solo por el modelo de un código de alarma y lo avisa con el evento
  `filtro_manual`. Arregla una regresión de citas de la fase 8.
- La API rechaza un `tool_result` que mezcle bloques `text` y `search_result`.
- Los factores de riesgo tienen dirección y umbral mínimo (`sensor_factors`).
- `tests/test_docs_links.py` revisa los enlaces relativos de los `.md`.
Siguientes pasos: `docs/00-plan-general.md`.
Fase 12 terminada (mantenimiento predictivo con datos **SIMULADOS**: `lecturas_sensores` en la
planta de ejemplo con `scripts.generar_sensores_ejemplo`; modelo `riesgo_v1` con
`scripts.entrenar_riesgo` y model card en `docs/modelo-riesgo.md`; herramienta `riesgo_de_falla`
en el agente v1 (prompt `agente_v2`) y el MCP, fuera del flujo automático de alarmas;
`GET /v1/riesgo` y página `/riesgo`; solo la planta de ejemplo; el grafo v2 aún no lo usa; ver
`docs/fase-12-mantenimiento-predictivo.md`).
Fase 11: listo para producción sin deploy público (`docs/fase-11-produccion.md`,
`docs/operacion.md`; `deploy.yml` NO PROBADO, Terraform validado y no aplicado).
