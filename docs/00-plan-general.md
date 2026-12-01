# Plan general — asistente-ia

## Objetivo

Subir una base de datos de cualquier negocio y hacerle preguntas en español. El asistente
responde con datos reales, muestra la consulta SQL que usó y nunca modifica los datos.

Además de ser útil, el proyecto demuestra los requisitos que más piden las vacantes de
AI Engineer:

| Requisito | Dónde aparece |
|---|---|
| LLM APIs | SDK de Anthropic con respuestas en streaming (fase 2) |
| Tool calling / agentes | Agente text-to-SQL con herramientas (fase 3) |
| Prompt engineering | System prompt versionado y prompt caching (fases 2 y 6) |
| RAG + embeddings | Búsqueda de tablas y glosario con pgvector (fase 4) |
| Evals | Set de preguntas con respuesta esperada y métricas (fase 5) |
| Observabilidad | Tokens, costo y latencia por petición (fase 6) |
| Python + FastAPI | Todo el backend |
| DevOps | Docker Compose, GitHub Actions y deploy (fases 0 y 7) |

## Arquitectura

```
Navegador ──► FastAPI ──► Agente (Claude + herramientas)
                 │              │
                 │              ├─ listar_tablas / describir_tabla
                 │              ├─ buscar_contexto (RAG en pgvector)
                 │              └─ ejecutar_consulta (SQLite en modo solo lectura)
                 │
                 ├─ Postgres + pgvector: datasets, embeddings, bitácora de peticiones
                 └─ DATA_DIR: un archivo SQLite por base subida
```

## Fases

- [x] **0. Arranque** — estructura, CLAUDE.md, uv, FastAPI con `/health`, Docker Compose
      (API + Postgres/pgvector), ruff, pytest y CI.
- [ ] **1. Carga de datos** — subir SQLite, CSV o Excel; convertir CSV/Excel a SQLite; guardar
      en `DATA_DIR`; registrar el dataset en Postgres; endpoint para ver tablas, columnas y
      filas de muestra.
- [ ] **2. Chat con Claude** — endpoint `/chat` con streaming, system prompt versionado y
      manejo de errores de la API.
- [ ] **3. Agente text-to-SQL** — tool calling con `listar_tablas`, `describir_tabla` y
      `ejecutar_consulta`; validación de solo lectura en dos capas; límite de filas y tiempo;
      la respuesta incluye la consulta usada.
- [ ] **4. RAG** — glosario del negocio editable y descripción de tablas; embeddings y búsqueda
      en pgvector para mandar al modelo solo el contexto relevante en bases grandes.
- [ ] **5. Evals** — base de ejemplo con preguntas y respuestas esperadas; mide exactitud del
      resultado, uso correcto de herramientas y consultas bloqueadas; reporte comparando modelos.
- [ ] **6. Observabilidad y costo** — bitácora por petición (tokens, costo, latencia,
      herramientas); prompt caching del esquema; endpoint de métricas.
- [ ] **7. Frontend, deploy y CI** — página de chat (subir base y preguntar) servida por
      FastAPI; deploy en un servicio gratuito; CI completo.
- [ ] **8. README de portafolio** — diagrama, decisiones, resultados de evals y demo.

## Decisiones iniciales

- **uv** en lugar de pip/venv a mano: un comando instala todo y el `uv.lock` fija versiones.
- **SQLite para los datos del usuario**: un archivo por base, fácil de abrir en modo solo
  lectura. CSV y Excel se convierten a SQLite al subirlos.
- **Postgres + pgvector para la app**: guarda metadatos, embeddings y bitácora en un solo lugar.
- **Haiku 5.5 por defecto** por costo; Sonnet 5.5 como opción para preguntas complejas y para
  comparar en las evals.
