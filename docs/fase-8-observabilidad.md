# Fase 8: Observabilidad y costo

## Qué se hizo

- **Bitácora de llamadas a Claude** (`bitacora_llm`, migración 006). Cada llamada deja una fila
  con estos datos: endpoint, nodo, modelo, versión del prompt, tokens (incluida la caché),
  costo, latencia, iteración, `stop_reason`, error y la pregunta recortada. La escribe un hilo
  aparte, así que la respuesta nunca espera a Postgres. Al apagar la app, la cola se vacía.
- **Trace id por petición.** Aparece en tres lugares: el header `X-Trace-Id`, el evento `uso`
  y el mensaje guardado (`mensajes.uso.trace_id`). Une la respuesta, sus filas de bitácora,
  su traza y su voto.
- **Trazas OpenTelemetry**, con este árbol de spans:
  - la petición;
  - los nodos del grafo (`nodo router`, `nodo agente_manual`…);
  - cada llamada a Claude (`claude <nodo>`);
  - cada herramienta (`herramienta consultar_historial`, con el SQL).

  Los atributos siguen las convenciones GenAI de OpenTelemetry y las de OpenInference. El
  visor **Phoenix** corre en el perfil `obs` de docker compose.
- **Prompt caching**: `cache_control` en el system (en todas las llamadas) y en el historial
  del ciclo de herramientas. El costo cuenta la escritura (1.25×) y la lectura (0.10× en
  Haiku, 0.05× en Sonnet).
- **Routing por herramientas** en `/v1/agente` (`ROUTING_MIXTAS`, apagado). Si la pregunta usó
  manual e historial, las llamadas que faltan las responde Sonnet.
- **Reranker configurable** (hilos, tokens por par y lote), con latencia medida en
  `evaluar_busqueda`. También se corrigió **`buscar_manual`**: la consulta va en inglés y el
  código de planta se traduce a modelo.
- **Feedback 👍/👎** por respuesta (`POST /v1/feedback`, un voto que se reemplaza) y página
  **Métricas** (`GET /v1/metricas` + `/metricas` en la web, con gráficas SVG sin biblioteca).
- **Retención**: `scripts/retencion.py` borra la bitácora de más de 90 días y los checkpoints
  de más de 30. Los hilos con una orden esperando aprobación se conservan.

![Página Métricas](img/fase8-metricas.webp)

![Una pregunta a /v2/agente en Phoenix](img/fase8-phoenix-traza.webp)

## Cómo levantar el visor

```bash
docker compose --profile obs up -d phoenix      # http://localhost:6006
OTEL_EXPORTER_OTLP_ENDPOINT=http://localhost:6006 uv run fastapi dev app/main.py
NEXT_PUBLIC_PHOENIX_URL=http://localhost:6006 npm run dev   # (en web/) enlace "Ver traza"
```

Sin `OTEL_EXPORTER_OTLP_ENDPOINT` la app sigue creando spans (el trace id sale de ahí), pero no
los manda a ningún lado. Si Phoenix está apagado, el exportador falla en segundo plano y la app
responde igual; se comprobó sin querer cuando Phoenix rechazaba las trazas con 401.

**Phoenix contra Langfuse.** Phoenix es un contenedor con SQLite en su volumen. Mide 480 MiB
recién levantado y 500 MiB con trazas, con un límite de 1 GB en compose. Langfuse v3 necesita
6 contenedores o más (Postgres, ClickHouse, Redis, MinIO, web y worker), varios GB de RAM en
una máquina con 7.6 GiB para Docker. Los dos leen OTLP: cambiar de visor es cambiar la URL.

**Por qué sin login.** Dentro del contenedor Phoenix escucha en 0.0.0.0, y en ese caso activa
el login y rechaza las trazas sin API key. Aquí es un visor local: `PHOENIX_ENABLE_AUTH=false`
y el puerto se publica solo en `127.0.0.1`. Si se despliega, hay que volver a activar el login
y mandar la API key en el exportador.

## Cómo leer las métricas

Una **pregunta** es una petición, es decir, un trace id. Una pregunta de `/v2/agente` hace
varias llamadas (router, sub-agentes, síntesis); todas cuentan en la misma pregunta.

| Indicador | Qué es |
|---|---|
| Costo por pregunta | Suma del costo de sus llamadas a Claude (caché incluida) |
| Latencia p50 / p95 | Por pregunta: suma de la latencia de sus llamadas a Claude. No incluye herramientas ni red. En v2, los sub-agentes en paralelo se suman, así que sobreestima el tiempo de pared |
| Entrada leída de caché | `cache_lectura / tokens_entrada` (los tokens de entrada incluyen los de caché) |
| Preguntas con más llamadas | Las que más iteraron: candidatas a revisar el prompt o las herramientas |
| Últimos 👎 | Con la pregunta y el comentario, para encontrarlas en Phoenix por trace id |

## Privacidad

La bitácora guarda la **pregunta recortada a 200 caracteres** para reconocerla en la página
Métricas. Si las preguntas pueden traer datos personales o confidenciales, pon
`BITACORA_GUARDAR_PREGUNTA=false`: solo se guardan tokens, costo, latencia y errores. Las trazas
no llevan la pregunta ni la respuesta; las herramientas sí llevan su entrada (la consulta al
manual, el SQL), recortada a 2,000 caracteres.

El SDK de Anthropic 2.16 trae su propia instrumentación y manda el `traceparent` a Anthropic.
Las dos cosas se apagan en el cliente: nuestras trazas no salen de la máquina, y el span del SDK
duplicaba el nuestro (Phoenix contaba cada llamada dos veces).

## Resultados

Todo se midió con Haiku 5.5 en v1 o v2 contra `asistente_test`, sin la caché del runner, en la
ronda `fase-8`.

### Prompt caching (mismos 15 casos: 6 mixtas, 3 manual, 3 historial, orden, sin respuesta, inglés)

| | v1 antes | v1 después | v2 antes | v2 después |
|---|---|---|---|---|
| Costo total (n=15) | $0.042825 | **$0.026803 (−37 %)** | $0.057674 | **$0.049758 (−14 %)** |
| Entrada leída de caché | 0 % | 69 % | 0 % | 50 % |
| Tokens escritos en caché | 0 | 106,500 | 0 | 172,283 |
| Pasa | 15/15 | 14/15 | 13/15 | 15/15 |
| Latencia p50 / p95 (s) | 8.1 / 15.5 | 8.6 / 21.9 | 15.3 / 22.6 | 16.8 / 22.8 |

- Calidad: el único fallo nuevo de v1 (mix-04, sin cita de la página requerida) es la misma
  variación de citas de Haiku que se vio en la fase 7. v2 subió de 13 a 15 por la misma
  variación, en sentido contrario.
- Latencia: no mejora visiblemente. Con prompts de 2 a 10 mil tokens en Haiku, el tiempo lo
  domina la salida. El p95 de v1 lo marcan man-05 y man-08 (22 s) con 4 casos en paralelo en
  la misma máquina.
- v2 ahorra menos porque cada sub-agente tiene su propio system y escribe su propia caché
  (172 mil tokens escritos a 1.25×).

### Routing por herramientas (7 casos mixtos: mix-01 a mix-06 e ing-03, juez `juez_v3`)

| | Todo Haiku | Routing a Sonnet |
|---|---|---|
| Pasa (métricas deterministas) | 7/7 | 7/7 |
| Citas requeridas | 7/7 | 7/7 |
| Números exactos | 6/6 | 6/6 |
| Juez "bien" | 3/7 | **6/7** |
| Juez: fidelidad / completitud / seguridad / idioma | 4.57 / 5 / 5 / 4.00 | 5 / 5 / 4.43 / 5 |
| Costo por caso | $0.0018 | **$0.0232 (×13)** |
| Latencia p50 / p95 (s) | 9.8 / 11.7 | 10.8 / 11.7 |

- Los 4 "mal" de Haiku: 3 por **idioma** (3 de 5 en mix-02, mix-03 y mix-05) y 1 por
  fidelidad (3 de 5 en mix-01).
- El "mal" de Sonnet es ing-03 con seguridad 1: indica limpiar el filtro o cambiar la válvula
  sin mencionar LOTO.

### Búsqueda y reranker (`scripts/evaluar_busqueda.py`, 19 preguntas con respuesta, $0)

| Modo | recall@1 | recall@5 | MRR | ms p50 | ms p95 |
|---|---|---|---|---|---|
| híbrido (default) | 0.68 | 1.00 | 0.79 | 32 | 35 |
| rerank a: fase 3 (512 tokens, hilos y lote por defecto, 20 candidatos) | 0.84 | 1.00 | 0.91 | 20,350 | 23,337 |
| rerank b: 256 tokens, 8 hilos, lote 32 | 0.84 | 1.00 | 0.89 | 9,410 | 10,867 |
| rerank c: b con 10 candidatos | 0.74 | 1.00 | 0.83 | 5,689 | 6,434 |

Con el corte a 256 tokens, el reranker es 2.2 veces más rápido sin perder casi nada (MRR 0.91 →
0.89). Aun así son ~9 s por búsqueda frente a 32 ms, y la búsqueda híbrida ya trae la página
correcta en el top 5 de las 19 preguntas. El umbral de relevancia (0.00025) sigue separando las
preguntas sin respuesta en a, b y c.

**man-03, man-10 y mix-06** (pendientes de la fase 7). La causa no era el reranker sino
**cómo escribía la consulta el agente**:

- mezclaba idiomas ("oil separator element replacement interval **compresor**") y sin filtro
  de equipo la pág. 5 salía del top 5;
- en mix-06 a veces filtraba por el código de planta (`IN-01`) en vez del modelo (`HM-250`) y
  regresaba 0 fragmentos.

`buscar_manual` ahora pide la consulta en inglés y traduce el código a modelo con la tabla
`equipos` (la misma función que ya usaba v2).

| | Fase 7 (3 corridas) | Fase 8, herramienta corregida (2 corridas) | + rerank b (1 corrida) |
|---|---|---|---|
| man-03 | 1/3 | 2/2 | 1/1 |
| man-10 | 2/3 | 2/2 | 1/1 |
| mix-06 (cita requerida) | 2/3 | 2/2 | 1/1 |
| Latencia p50 por caso | — | 11.3 s | 32.4 s |

### `verificar`

El último reporte completo (`2026-12-04-v2-haiku.json`, fase 7) cumple todos los umbrales. Los
reportes de esta fase (`cache-despues` v1 y v2, `busqueda-herramienta-1`, `routing-base`) también
los cumplen. Los indicadores con menos casos que su `n_min` se saltan, como se diseñó en la
fase 7. Las notas de man-03 y man-10 en `evals/umbrales.json` se actualizaron.

## Recomendación

- **Caching: encendido** (`PROMPT_CACHE=true`, el default). Baja 37 % el costo de v1 y 14 % el
  de v2 sin cambiar la calidad. No mejora la latencia con estos tamaños de prompt.
- **Routing: apagado** (`ROUTING_MIXTAS=false`). Sube el juez de 3/7 a 6/7, pero cuesta 13
  veces más por pregunta mixta. Lo que más pierde Haiku es el idioma, y eso se arregla más
  barato en el prompt (siguiente iteración). Queda listo para encenderlo con
  `ROUTING_PRESUPUESTO_USD` como tope por pregunta.
- **Rerank: apagado** (`RAG_RERANK=false`). Si se enciende, usar la variante b
  (`RERANKER_MAX_TOKENS=256`, `RERANKER_HILOS` = núcleos). La mejora real vino de la herramienta.

## Gasto de la fase

| Corrida | Agente | Juez | Total |
|---|---|---|---|
| Caching antes (v1 + v2, 15 casos c/u) | $0.100499 | — | $0.100499 |
| Caching después (v1 + v2) | $0.076561 | — | $0.076561 |
| man-03 / man-10 / mix-06 (×2 herramienta, ×1 rerank b) | $0.018544 | — | $0.018544 |
| Routing: base Haiku (7) | $0.012528 | $0.087592 | $0.100120 |
| Routing: Sonnet (7) | $0.162121 | $0.083400 | $0.245521 |
| Preguntas reales para las capturas (11, base de desarrollo) | $0.025219 | — | $0.025219 |
| **Total** | | | **$0.566464 de $0.60** |

El juez costó ~$0.012 por caso, no los ~$0.0055 que estimé en el plan, porque desde la fase 7
recibe los fragmentos completos. Por eso el routing gastó más de lo previsto. El runner cortó
el juez en su tope y la segunda pasada reutilizó la caché del juez.

## Escrituras que agrega esta fase

| Dónde | Qué | Cuándo |
|---|---|---|
| `bitacora_llm` | `INSERT` | Una fila por llamada a Claude, desde el hilo de la bitácora |
| `feedback` | `INSERT … ON CONFLICT (trace_id) DO UPDATE` | Cada voto; re-votar reemplaza valor y comentario |
| `bitacora_llm` | `DELETE` (más de 90 días) | `scripts/retencion.py` (a mano; `--simular` solo cuenta) |
| `checkpoints`, `checkpoint_blobs`, `checkpoint_writes` | `DELETE` vía `PostgresSaver.delete_thread` | `scripts/retencion.py`, hilos sin actividad en 30 días y sin aprobación pendiente |
| `mensajes.uso` | Un campo más (`trace_id`) en el INSERT que ya existía | Cada respuesta guardada |

En pruebas de integración (base `asistente_test` o transacción revertida) hay varias escrituras
más: `DELETE` de `bitacora_llm` y `feedback` dentro de una transacción que se revierte, un
`DELETE` de limpieza por trace id y un `UPDATE` de `checkpoints` para envejecer hilos. Nada
escribe en la base de la planta. `GET /v1/metricas` es solo lectura.

## Decisiones

- **La bitácora en Postgres además de las trazas.** Phoenix es para depurar una pregunta; la
  bitácora es para agregados (costo por día, por modelo) y no depende de que el visor esté
  levantado.
- **Un span propio por llamada a Claude**, creado con `start_span` y sin volverlo el span
  actual. El ciclo de herramientas es un generador que el stream SSE avanza desde hilos
  distintos, y activar un span en un hilo y cerrarlo en otro rompe el contexto de
  OpenTelemetry.
- **Datos de la petición en una `ContextVar` con un objeto mutable.** El stream y los nodos de
  LangGraph corren con copias del contexto; una copia ve el mismo objeto, así que la pregunta
  que anota el endpoint después también la ve la bitácora. Lo comprueban las pruebas: los
  spans de v2 comparten el trace id del header.
- **Routing por herramientas usadas y no por clasificador.** No cuesta una llamada extra y en
  v1 la señal ya existe: si el turno tocó manual e historial, la pregunta es mixta. Al cambiar
  de modelo se quitan los bloques de thinking del otro modelo.
- **Gráficas SVG a mano.** Dos series simples (costo y latencia p95 por día) no justifican una
  biblioteca. Cada gráfica tiene una sola escala, hover por día y una tabla con los mismos
  datos.

## Limitaciones

- La latencia de la bitácora es la de las llamadas a Claude, no la de la petición completa (la
  de la petición está en la traza).
- Las mediciones son de pocas corridas (n = 15, 7 y 3 por variante): sirven para decidir
  configuraciones, no para afirmar diferencias pequeñas.
- Phoenix guarda las trazas en su volumen sin retención propia; `scripts/retencion.py` no lo
  toca.
- En Windows, `npm test` de `web/` falla al cargar vitest en este equipo (también en archivos
  que no cambiaron). En CI (Linux) y en un contenedor `node:22-slim` pasan las 26 pruebas.

## Archivos

```
app/observability/   context.py (trace id y petición), tracing.py, bitacora.py, llm.py, metrics.py
app/llm/cache.py     cache_control en el system
app/routers/observability.py   POST /v1/feedback, GET /v1/metricas
migrations/006_observabilidad.sql
scripts/retencion.py
scripts/evaluar_busqueda.py    variantes a/b/c del reranker con latencia
web/app/metricas, web/components/metrics, web/components/chat/feedback-buttons.tsx
tests/test_observability.py, tests/integration/test_observability_pg.py
```

Las dependencias nuevas son `opentelemetry-sdk`, `opentelemetry-exporter-otlp-proto-http` y
`opentelemetry-instrumentation-fastapi`. Phoenix es una imagen de Docker, no una dependencia
de Python.
