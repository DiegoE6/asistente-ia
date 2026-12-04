# Fase 8 — Observabilidad y costo

Lee antes: `CLAUDE.md`, `docs/00-plan-general.md`, las notas de las fases 3 a 7 y
`evals/reportes/resumen-fase-7.md` (incluida la sección de correcciones).

**Primero preséntame el plan y espera mi "adelante"** (ver "Flujo de trabajo" en CLAUDE.md).

## Objetivo

Ver qué pasa adentro del copiloto (cada llamada, cada herramienta, cuánto tardó y cuánto costó)
y **bajar costo y latencia con datos**, sin perder calidad. Lo piden las vacantes como tracing,
monitoring, LLMOps y optimización de costo y latencia.

Cada optimización se mide con un **antes y después** usando el runner de evals de la fase 7.

**Presupuesto de la fase: $0.60 USD** (todas las corridas de medición). El plan debe estimar el
costo de cada corrida.

## 1. Bitácora de llamadas (en Postgres)

- Migración nueva: `bitacora_llm`, una fila por llamada a Claude: id de petición (trace id),
  conversación, endpoint (v1/v2/chat/preguntar/ocr/reporte), nodo o sub-agente, modelo,
  `prompt_version`, tokens de entrada, salida, **cache write y cache read**, costo, latencia,
  iteración, `stop_reason` y error (si hubo).
- Cada petición HTTP lleva un **trace id** que se devuelve en el evento `uso` y en un header.
- Se escribe sin bloquear la respuesta y sin romperla si Postgres falla (se registra el error y
  sigue). Explica cómo.
- Retención configurable de la bitácora y de los **checkpoints de LangGraph** (pendiente de la
  fase 5): un script que borra lo más viejo que N días. Es un DELETE: márcalo en el resumen.

## 2. Tracing con OpenTelemetry

- Instrumenta con **OpenTelemetry** (estándar, portable): un span por petición, por nodo del grafo,
  por llamada a Claude y por herramienta (con atributos: modelo, tokens, costo, SQL, fragmentos).
  Usa las convenciones de GenAI de OpenTelemetry si la versión lo permite.
- Visor local opcional en Docker (perfil `obs` en `docker-compose.yml`). Compara en el plan
  **Arize Phoenix** (un solo contenedor) contra **Langfuse self-hosted** (varios contenedores) y
  elige considerando que mi Docker tiene ~7 GB de RAM y ya corre Postgres y los modelos de
  embeddings. Nada se manda a servicios externos.
- La app funciona igual sin el visor (si no hay a dónde mandar trazas, no falla).
- Explícame en 2-3 líneas qué es un span y qué es una traza.

## 3. Prompt caching

- Usa `cache_control` de la API de Anthropic en lo que se repite entre llamadas: system prompt,
  definición de herramientas y, si conviene, el esquema de la base. Revisa el **tamaño mínimo
  cacheable** de cada modelo y ordena el contenido para que de verdad se aproveche.
- El costo ya calcula tokens de caché (fase 2); confírmalo con los precios de cache write/read.
- **Antes y después** con un subconjunto de evals (~15 casos, v1 y v2): costo, tokens cacheados y
  latencia. Reporta el % de ahorro real.

## 4. Inference routing (Haiku / Sonnet)

En la fase 7 Sonnet fue mejor según el juez pero ~14 veces más caro. Propón y mide **una**
estrategia, por ejemplo:
- por tipo de pregunta (el router de v2 o una heurística en v1: las mixtas a Sonnet), o
- en cascada: responde Haiku y solo se escala a Sonnet si la revisión de salida o la falta de
  citas indican una respuesta débil.

Configurable (apagada por default hasta medir). Mide con el subconjunto de evals: exactitud, juez
(`juez_v3`), costo y latencia contra "todo Haiku". Recomienda con datos si se queda encendida.

## 5. Búsqueda y reranker

- El reranker tarda ~1 s por candidato (~20 s por búsqueda). Optimízalo (longitud máxima de
  entrada, lotes, hilos de onnxruntime, menos candidatos) y mide la latencia.
- Con el reranker rápido, vuelve a correr `scripts/evaluar_busqueda.py` y los casos man-03,
  man-10 y mix-06 (pendientes en `evals/umbrales.json`). Si el rerank recupera la página
  requerida sin costo de latencia importante, propón activarlo por default.
- Si el problema es cómo el agente escribe la consulta (por ejemplo, la palabra "compresor" saca
  la pág. 5 del top 5), propón un ajuste a la herramienta o al prompt y mídelo.

## 6. Feedback y panel de métricas en la interfaz

- Botones 👍 / 👎 (con comentario opcional) en cada respuesta del chat. `POST /v1/feedback`
  ligado al trace id. INSERT en una tabla nueva: márcalo.
- Página **Métricas** en `web/`, con el estilo HMI: costo por día y por endpoint, latencia
  p50/p95, % de tokens servidos desde caché, uso por modelo, preguntas con más iteraciones,
  feedback (👍/👎) y las últimas respuestas con 👎 para revisarlas. Un endpoint de solo lectura
  agrega los datos de la bitácora.
- Si hay visor de trazas, liga cada respuesta a su traza.

## 7. Pruebas

- Bitácora: se escribe, no rompe la respuesta si falla, cálculo de costo con caché.
- Tracing con un exportador en memoria (spans esperados y sus atributos).
- Routing: la regla elige el modelo correcto en cada caso.
- Feedback y endpoint de métricas.
- Retención: borra solo lo viejo.
- Frontend: lint, typecheck, test y build; pruebas del componente de feedback si tiene lógica.

## 8. Dependencias permitidas

- Paquetes de OpenTelemetry (`opentelemetry-sdk`, el exportador OTLP y la instrumentación de
  FastAPI) y lo mínimo del visor que elijas. Justifica cada uno en el plan.
- Para la interfaz de métricas: si hace falta una librería de gráficas, una ligera y justificada.

## 9. Al terminar

1. ruff, pytest, y lint/typecheck/test/build de `web/` en verde; CI en verde.
2. Tabla **antes y después**: caching, routing y reranker (costo, latencia, exactitud y juez),
   con conteos (n) como en la fase 7, y el gasto real de la fase (≤ $0.60).
3. `verificar` contra `evals/umbrales.json` (incluido lo pendiente de man-03/man-10).
4. Captura de la página de Métricas y de una traza en el visor, en `docs/img/`.
5. `docs/fase-8-observabilidad.md`: qué se hizo, decisiones, cómo levantar el visor, cómo leer
   las métricas y los resultados.
6. Plan general, "Estado actual" de `CLAUDE.md` y `docs/prompts/README.md` actualizados.
7. Commits pequeños y `git push` a `main`.
8. Resumen: resultados clave, recomendación (caching, routing, rerank), gasto, dependencias y
   **cada INSERT/UPDATE/DELETE agregado**.
