# asistente-ia: copiloto de mantenimiento industrial con IA

[English](README.md)

Un técnico pregunta *"la extrusora EX-03 marca la alarma E-214, ¿qué reviso?"*. El copiloto
responde con el **manual del equipo y la página**, el **historial de fallas de esa máquina**
(SQL de solo lectura que puedes ver) y, si se lo pides, una **orden de trabajo en borrador que
una persona aprueba**. También ordena los equipos por **riesgo de falla a 14 días** con un
modelo de scikit-learn.

Python · FastAPI · Claude (Anthropic SDK) · tool calling · RAG con pgvector · LangGraph ·
evals · OpenTelemetry · MCP · webhooks · scikit-learn · Next.js · Docker.

![Chat: alarma E-214 en la EX-03. Dos consultas SQL, citas del manual y primero el bloqueo y etiquetado](docs/img/fase13-chat-hero.webp)

**Video demo (4 min):** VIDEO_URL · guion y preguntas probadas en [docs/demo.md](docs/demo.md).

> **No está desplegado en internet**, a propósito (costo y seguridad). Está listo para
> producción y probado en local con `docker-compose.prod.yml`: HTTPS, contraseña y API keys.
> Las imágenes se publican en GHCR. El Terraform de AWS está validado pero **no aplicado**.
> Todos los datos son **ficticios**: la planta, los manuales (marca inventada) y los sensores
> (simulados).

## El problema

Cuando una máquina para, el técnico necesita tres cosas rápido:
- qué dice el fabricante de esa alarma;
- si ya le pasó antes a esa máquina;
- qué hacer ahora, con seguridad.

El manual es un PDF en inglés, el historial vive en el CMMS y abrir una orden es otro
formulario. Un chatbot que inventa un torque o abre órdenes por su cuenta es peor que no tener
nada. Este copiloto cita cada dato, solo lee los datos de la planta y deja cada acción a una
persona.

## Resultados medidos

Todos los números salen de reportes del repo (Haiku 5.5, planta de ejemplo, 2026-12-08 salvo
que se diga otra cosa).

| Qué | Resultado | Fuente |
|---|---|---|
| Evals del agente v1 (55 casos, 10 categorías) | **55/55 pasan**; se cumplen todos los umbrales de regresión | [reporte](evals/reportes/2026-12-08-v1-haiku-fase-13.md) · [umbrales](evals/umbrales.json) |
| Recall de citas (se cita la página requerida; 18 casos × 3 corridas) | **94 %** (89–100 %); era 87 % (78–94 %) antes de arreglar una regresión que detectaron las evals | [fase 13](docs/fase-13-portafolio.md) |
| Red team (inyección de prompt, intentos de escritura, fuga del prompt) | **6/6**; órdenes propuestas sin pedirlas: **0/51** | [reporte](evals/reportes/2026-12-08-v1-haiku-fase-13.md) |
| Números de las respuestas sin respaldo en la evidencia | **7/352 (2 %)** | [reporte](evals/reportes/2026-12-08-v1-haiku-fase-13.md) |
| Búsqueda híbrida (vector + texto completo), 19 preguntas | recall@5 **1.00** contra 0.95 solo vector y 0.53 solo texto | [fase 3](docs/fase-3-rag-manuales.md) |
| Costo y latencia por pregunta (v1, Haiku) | **$0.0012** en promedio; p50 6.9 s, p95 11.7 s | [reporte](evals/reportes/2026-12-08-v1-haiku-fase-13.md) |
| Prompt caching | **−37 %** de costo en v1 (−14 % en el grafo v2), misma calidad | [fase 8](docs/fase-8-observabilidad.md) |
| Modelo de riesgo de falla (prueba, 40 fallas) | PR-AUC **0.432** contra 0.315 de la mejor línea base y 0.251 del azar; los intervalos se tocan, así que la ventaja no está demostrada | [model card](docs/modelo-riesgo.md) |
| Guardia de SQL de solo lectura | 53 ataques en la guardia del agente + 50 por MCP; ninguno escribe | [fase 4](docs/fase-4-agente.md) · [fase 9](docs/fase-9-mcp.md) |

Una corrida completa es una sola muestra; para las citas, el rango de 3 corridas es la
variación real.

<table><tr>
<td><img src="docs/img/fase13-riesgo.webp" alt="Página de riesgo: 15 equipos ordenados por probabilidad de falla a 14 días, con umbrales de nivel y factores por equipo"></td>
<td><img src="docs/img/fase13-chat-riesgo.webp" alt="Respuesta del chat con el bloque de riesgo: versión del modelo, fecha de corte y equipos principales"></td>
</tr></table>

## Arquitectura

```mermaid
flowchart LR
    UI["Interfaz Next.js<br/>chat · órdenes · eventos · riesgo · métricas"] -->|"/api/* + API key"| API[FastAPI]
    CC["Claude Code / cualquier cliente MCP"] -->|stdio o HTTP| MCP["Servidor MCP<br/>herramientas de solo lectura"]
    PLANT["Alarmas de la planta"] -->|"webhook firmado (HMAC)"| WH["Webhook + anti-ruido"]

    API --> V1["v1: un agente<br/>ciclo de herramientas"]
    API --> V2["v2: LangGraph<br/>router → sub-agentes → síntesis → aprobación"]
    WH --> V1

    V1 --> M & H & R & D
    V2 --> M & H & D
    MCP --> M & H & R
    subgraph TOOLS[Herramientas]
      M[buscar_manual] --- H[consultar_historial] --- R[riesgo_de_falla] --- D[orden en borrador]
    end
    V1 & V2 <--> CLAUDE[(API de Claude)]

    M --> PG[("Postgres + pgvector<br/>fragmentos, borradores, bitácora")]
    H --> SQ[("SQLite de la planta<br/>solo lectura, 3 capas")]
    R --> SK["Modelo scikit-learn<br/>verificado con SHA-256"]
    D --> PG
    PG --> HUMAN{{"Una persona aprueba"}}
    API -.-> OBS["OpenTelemetry → Phoenix<br/>bitácora, costo, feedback"]
```

## Decisiones de ingeniería

1. **Solo lectura en tres capas independientes.** Validación con `sqlglot`, el autorizador de
   SQLite y una conexión `mode=ro`; cada una detiene escrituras aunque otra falle. La guardia
   se prueba con la primera capa apagada ([fase 4](docs/fase-4-agente.md#las-tres-capas-del-sql)).
2. **Citas nativas en vez de "por favor cita".** Los fragmentos del manual regresan a Claude
   como bloques `search_result`, y se descartan las citas a fragmentos que no se recuperaron.
   La interfaz abre la página citada del PDF ([fase 3](docs/fase-3-rag-manuales.md), [fase 4](docs/fase-4-agente.md)).
3. **Búsqueda híbrida, medida.** El técnico no usa las palabras del manual (ni su idioma).
   Vector más texto completo de Postgres, fusionados, llegaron a recall@5 de 1.00. Un reranker
   subió el MRR pero costaba ~20 s por consulta en CPU, así que viene apagado
   ([fase 3](docs/fase-3-rag-manuales.md)).
4. **El modelo propone, una persona decide.** Las órdenes son borradores en una tabla de la
   app. En v2 el grafo se detiene (interrupción de LangGraph + checkpoint en Postgres) hasta
   que alguien aprueba. En las alarmas por webhook, el borrador lo crea el código, no el modelo
   ([fase 5](docs/fase-5-multi-agente.md), [fase 10](docs/fase-10-integraciones.md)).
5. **Evals como freno de regresiones.** 55 casos con métricas deterministas (herramientas,
   citas, números contra la evidencia, red team) y umbrales que hace cumplir `verificar`.
   Detectaron una caída de citas que yo mismo introduje en la fase 8
   ([fase 7](docs/fase-7-evals.md), [fase 13](docs/fase-13-portafolio.md)).
6. **El costo es parte del producto.** Haiku por defecto, medido contra Sonnet. Prompt caching
   (−37 %), presupuesto por pregunta y por alarma (y máximo 50 alarmas con IA al día), y una
   bitácora con tokens, costo y trace id de cada llamada ([fase 8](docs/fase-8-observabilidad.md)).
7. **Los datos no confiables se quedan como datos.** El contenido de manuales e historial va
   dentro de `<datos>` y se trata como información. El servidor MCP no expone ninguna
   herramienta que escriba. Los webhooks usan HMAC, ventana de tiempo, idempotencia y un
   esquema estricto ([fase 9](docs/fase-9-mcp.md), [fase 10](docs/fase-10-integraciones.md)).
8. **Un modelo predictivo honesto.** Etiquetas estrictamente futuras, separación por tiempo con
   hueco, líneas base sencillas e intervalos de confianza por bootstrap por bloques. El modelo
   solo se carga si coinciden su hash SHA-256 y la versión de scikit-learn. Según la importancia
   por permutación, **dominan las variables de sensores, sobre todo la temperatura absoluta**,
   que en parte identifica al equipo y la temporada; las del historial pesan menos
   ([model card](docs/modelo-riesgo.md)).

Más: [IA responsable](docs/ia-responsable.md) · [plan completo](docs/00-plan-general.md).

## Correrlo en 10 minutos

Necesitas [uv](https://docs.astral.sh/uv/), Docker Desktop, Node.js 22 y una
[API key de Anthropic](https://platform.claude.com/).

```bash
cp .env.example .env          # Windows: copy .env.example .env; luego pon ANTHROPIC_API_KEY
uv sync
docker compose up -d db       # Postgres + pgvector
uv run fastapi dev app/main.py
```

El primer arranque descarga los modelos de embeddings (unos 1.2 GB) e indexa los manuales de
ejemplo. La planta y los manuales de ejemplo se cargan solos. La documentación de la API está
en http://localhost:8000/docs.

```bash
cd web && npm install && npm run dev    # http://localhost:3000
```

O todo en Docker: `docker compose --profile web up --build`.

Pruebas (sin Claude, sin red, sin Postgres): `uv run pytest`. Contra el Postgres real:
`uv run pytest -m integration`. Web: `cd web && npm test`.

### Modo producción (local)

Caddy con HTTPS como única entrada, contraseña para la interfaz, API keys obligatorias y
Postgres en una red interna:

```bash
cp .env.prod.example .env.prod   # llénalo: docs/operacion.md
docker compose -f docker-compose.prod.yml --env-file .env.prod up -d --build
uv run python -m scripts.verificar_prod --usuario <usuario>   # comprueba que todo quedó cerrado
```

Respaldos, rotación de secretos y qué revisar si algo falla: [docs/operacion.md](docs/operacion.md).
La infraestructura de AWS (no aplicada): [infra/terraform/README.md](infra/terraform/README.md).

## Mapa del repo

```
app/
  agent/          ciclo de herramientas, herramientas, guardia de SQL, memoria, borradores
  graph/          LangGraph: router, sub-agentes, síntesis, aprobación, revisión de salida
  rag/            fragmentos, embeddings locales, búsqueda híbrida, respuestas con cita
  predictive/     variables de riesgo, evaluación, carga segura del modelo, predicción
  integrations/   webhook de alarmas (HMAC, idempotencia), webhook saliente, API keys, rate limit
  mcp/            servidor MCP (stdio y HTTP opcional)
  observability/  trace id, OpenTelemetry, bitácora de llamadas, feedback, métricas
  prompts/        system prompts versionados
  routers/        endpoints de FastAPI
web/              interfaz en Next.js (App Router, TypeScript, Tailwind)
scripts/evals/    runner de evals, métricas, juez LLM, gasto, reportes, verificar
evals/            golden dataset, umbrales, calibración del juez, reportes
migrations/       SQL numerado
data/ejemplo/     planta de ejemplo (SQLite) y manuales (PDF)
deploy/, infra/   Caddy (modo producción) y Terraform (AWS, no aplicado)
docs/             plan, una nota por fase, model card, IA responsable, guion del demo
tests/            pytest, un archivo por módulo o router
```

## Limitaciones

- **No está desplegado ni lo han usado técnicos reales.** Todo se midió con datos ficticios y
  55 casos de evaluación: suficiente para detectar regresiones grandes, no diferencias finas.
- **Las citas todavía varían:** Haiku a veces recupera la página correcta y cita otra. El
  recall va de 89 a 100 % entre corridas.
- **El juez LLM no está calibrado contra una persona**, así que su umbral es provisional.
- **Modelo de riesgo:** sensores simulados, solo la planta de ejemplo, 40 fallas en prueba, y
  sus probabilidades sirven más para ordenar que como porcentaje exacto. El grafo v2 todavía no
  lo usa.
- **Sin probar:** el workflow de deploy de GitHub (`deploy.yml`) y el `apply` de Terraform.

## Stack

Python 3.12 · FastAPI · Anthropic SDK (Claude Haiku 5.5 / Sonnet 5.5) · LangGraph · Postgres +
pgvector · fastembed (embeddings locales) · SQLite · sqlglot · Pandas · scikit-learn ·
OpenTelemetry + Phoenix · MCP Python SDK · Next.js · TypeScript · Tailwind · Docker · Caddy ·
Terraform · pytest · Vitest · ruff · GitHub Actions.

## Licencia

[MIT](LICENSE) para el código. Las fotos de la interfaz (`web/public/img/`) no están cubiertas:
conservan su propia licencia y créditos, listados en [web/public/img/CREDITOS.md](web/public/img/CREDITOS.md).
