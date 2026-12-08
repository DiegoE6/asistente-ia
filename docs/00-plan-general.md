# Plan general — Copiloto de mantenimiento industrial

## Objetivo

Un asistente para técnicos e ingenieros de mantenimiento de una planta. Responde en español
(o inglés) usando tres fuentes:

1. **Manuales técnicos** de los equipos (PDF, casi siempre en inglés) → RAG con citas a la página.
2. **Historial de la planta**: equipos, órdenes de trabajo, fallas, refacciones (base de datos)
   → consultas SQL de solo lectura.
3. **Acciones**: abrir una orden de trabajo en borrador, que una persona confirma antes de guardar.

Ejemplos de preguntas:

- "La extrusora EX-03 marca la alarma E-214, ¿qué reviso primero?"
- "¿Cuántas veces ha fallado EX-03 este año y qué refacciones se le cambiaron?"
- "¿Qué equipos tienen más horas de paro en el último trimestre?"
- "Abre una orden para revisar el rodamiento del motor principal de EX-03."

El usuario puede subir sus propios manuales y su propia base (SQLite, CSV o Excel) o usar la
planta de ejemplo que trae el proyecto.

Por qué este sector: Nuevo León es manufactura y nearshoring, y las vacantes de IA de la región
(Clarios, Corning, Johnson Controls, Chemours) piden asistentes y agentes para ingeniería y
operación. Ver `docs/investigacion-vacantes.md`.

## Arquitectura

```
Frontend (Next.js) ──► API FastAPI /v1 ──► Orquestador (LangGraph)
                          │                    ├─ Agente de diagnóstico ─► buscar_manual (RAG)
                          │                    ├─ Agente de historial ───► consultar_historial (SQL ro)
                          │                    └─ Agente de órdenes ─────► crear_borrador_orden
                          │                                                  └─ confirmación humana
                          ├─ Webhook /v1/webhooks/alarmas ◄── alarma simulada (SCADA/PLC)
                          ├─ Servidor MCP ──► mismas herramientas para Claude Desktop / Claude Code
                          │
                          ├─ Postgres + pgvector: manuales (chunks + embeddings), datos de la app,
                          │                       trazas, feedback
                          └─ DATA_DIR: bases del usuario en SQLite (abiertas en modo solo lectura)
```

## Fases

Cada fase cubre conceptos que piden las vacantes (columna "Cubre").

| # | Fase | Qué se construye | Cubre |
|---|---|---|---|
| 0 | ✅ Arranque | Estructura, FastAPI `/health`, Docker Compose (API + Postgres/pgvector), uv, ruff, pytest, CI | Python, Docker, Git, CI/CD |
| 1 | ✅ Datos de la planta | Planta de ejemplo (equipos, órdenes, fallas, refacciones, alarmas); carga de base propia (SQLite/CSV/Excel) y de manuales PDF con texto por página; las páginas escaneadas se marcan para OCR (se procesan con la visión de Claude en la fase 2); endpoint de esquema | SQL, Postgres, ingesta de datos, document intelligence |
| 2 | ✅ Chat con Claude | `/v1/chat` con streaming, system prompt versionado, salidas estructuradas, OCR de páginas escaneadas con visión, manejo de errores y reintentos | LLM APIs, prompt engineering, structured outputs, document intelligence |
| 3 | ✅ RAG sobre manuales | Extracción de PDF, chunking, embeddings multilingües, búsqueda híbrida (vectorial + texto), reranking, respuesta con cita (manual y página) | RAG, embeddings, vector DB, semantic search, reranking |
| 4 | ✅ Agente con herramientas | Tool calling con el SDK de Anthropic: `buscar_manual`, `consultar_historial` (text-to-SQL solo lectura), `crear_borrador_orden` con confirmación humana; guardrails y defensa contra prompt injection (texto malicioso dentro de un manual o una pregunta); memoria de conversación | Agentes, function calling, guardrails, seguridad de LLMs, human-in-the-loop, contexto y memoria |
| 5 | ✅ Multi-agente | Grafo con LangGraph en `/v2/agente`: router con salida estructurada, sub-agentes del manual y del historial en paralelo, síntesis con cita, agente de órdenes con aprobación humana (`interrupt` + checkpointer en Postgres), presupuesto por pregunta y revisión de salida en código | LangGraph/LangChain, multi-agent orchestration |
| 6 | ✅ Frontend | App en Next.js (`web/`): chat con el agente v1/v2 en streaming, recorrido de herramientas y nodos, citas que abren la página del manual, aprobación de órdenes, bandeja de órdenes, fuentes y manuales; pensada también para celular | Full stack, React/Next.js, UX de IA |
| 7 | ✅ Evals | Golden dataset de preguntas con respuesta esperada; recall de RAG, exactitud de SQL, herramienta correcta, LLM-as-judge (calibración provisional: sin calificación humana independiente), tasa de falsas alarmas; set de red teaming (jailbreaks, intentos de modificar datos); umbrales de regresión | Evals, regression testing, golden datasets, red teaming |
| 8 | ✅ Observabilidad y costo | Trazas por petición (OpenTelemetry + Phoenix en Docker; ✅ ver `docs/fase-8-observabilidad.md`), tokens, costo, latencia, feedback 👍👎, prompt caching, inference routing (Haiku para lo simple, Sonnet para lo complejo), audit trail de cada acción | Tracing, monitoring, LLMOps, optimización de costo y latencia |
| 9 | ✅ Servidor MCP | Servidor MCP de solo lectura (`python -m app.mcp`, stdio; HTTP opcional en `/mcp` con token): tools `buscar_manual`, `describir_historial`, `consultar_historial` y `listar_equipos`, páginas de manual y catálogo de alarmas como resources, prompt `diagnosticar_alarma`; para Claude Code y Claude Desktop (ver `docs/fase-9-mcp.md`) | MCP |
| 10 | ✅ Integraciones | Webhook `/v1/webhooks/alarmas` con firma HMAC, ventana anti-reenvío e idempotencia; el agente v1 diagnostica y el código crea el borrador (anti-ruido, presupuesto y tope diario); webhook saliente firmado con reintentos y dead letter; API keys hasheadas con permisos, rate limit GCRA en Postgres y política de versiones; página Eventos (ver `docs/fase-10-integraciones.md`) | Webhooks, API design, auth, rate limits |
| 11 | ✅ Listo para producción | Sin deploy público (decisión de costo y seguridad): imágenes de producción, `docker-compose.prod.yml` con HTTPS y candados probado en local, CI/CD a GitHub Container Registry, Terraform para AWS con OIDC validado pero no aplicado, respaldos y runbook | DevOps, Docker, CI/CD, IaC, seguridad |
| 12 | ✅ Mantenimiento predictivo | Lecturas de sensores simuladas y reproducibles; modelo de riesgo a 14 días con Pandas y Scikit-learn (división por tiempo, prueba anti-fuga, líneas base, IC por bootstrap, carga segura); herramienta `riesgo_de_falla` en el agente v1 y el MCP, `GET /v1/riesgo` y página `/riesgo`; model card en `docs/modelo-riesgo.md` | ML clásico, Pandas, NumPy, Scikit-learn |
| 13 | ✅ Portafolio | README en inglés y español con resultados medidos y enlazados, diagrama, guion del video demo probado, IA responsable (`docs/ia-responsable.md`) y arreglo de una regresión de citas que detectaron las evals (ver `docs/fase-13-portafolio.md`) | Documentación, responsible AI |

## Siguientes pasos

Las 13 fases están terminadas. Lo que sigue, en orden de valor:

1. **Grabar el video** con `docs/demo.md` y poner el enlace en los dos README.
2. **Calibrar al juez con una persona** (`evals/calibracion.md`) para que su umbral deje de ser
   provisional.
3. **Riesgo v2:** normalizar cada sensor contra su propio equipo (la temperatura absoluta hoy
   pesa por identidad y temporada), usarlo también en el grafo v2 y medir con más historia.
4. **Citas:** las fallas que quedan son "recuperó la página y citó otra" (Haiku); medir si una
   instrucción en el prompt o Sonnet en la síntesis las quita sin subir mucho el costo.
5. **Deploy público** cuando haya presupuesto: aplicar el Terraform y probar `deploy.yml`.

Extras opcionales (deseables en varias vacantes de EE. UU.):

- **Modo voz** para el técnico en piso (voz a texto → agente → texto a voz).
- **GraphRAG**: grafo de equipos, componentes y fallas para preguntas de relación ("¿qué equipos comparten este rodamiento?").
- **Fine-tuning** ligero (LoRA) de un modelo open source para clasificar fallas, comparado contra Claude.
- **Claude vía AWS Bedrock** como proveedor alterno, para mostrar el uso de una plataforma cloud de IA.

## Decisiones

- **El frontend se adelantó a la fase 6** (antes era la 10) para poder ver y probar el producto
  completo antes de medirlo con evals. Las fases siguientes se recorrieron un número; las notas
  de las fases 1-5 que mencionan "fase 6 (evals)" se refieren a la que ahora es la 7.

- **uv** para dependencias: un comando instala todo y `uv.lock` fija versiones en todos lados.
- **SDK de Anthropic primero, LangGraph después**: en la fase 4 el agente se hace a mano para
  entender cómo funciona el ciclo de tool calling; en la fase 5 se usa LangGraph para orquestar
  varios agentes, que es lo que piden las vacantes.
- **Solo lectura sobre los datos de la planta**: el agente nunca modifica el historial. Las
  órdenes nuevas se guardan como borrador en una tabla propia de la app y solo se confirman
  con un clic de una persona.
- **Embeddings multilingües locales**: los manuales están en inglés y las preguntas en español;
  un modelo multilingüe encuentra el fragmento correcto sin traducir y sin costo por uso.
- **Postgres + pgvector** para todo lo de la app (chunks, embeddings, órdenes en borrador,
  trazas): una sola base, un solo contenedor.
- **Haiku 5.5 por defecto** por costo; Sonnet 5.5 configurable y comparado en las evals.
- **Datos de ejemplo ficticios** y manuales de dominio público o generados: nada confidencial.
