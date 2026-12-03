# Fase 3 — RAG sobre los manuales

Lee antes: `CLAUDE.md`, `docs/00-plan-general.md`, `docs/fase-1-datos-planta.md` y
`docs/fase-2-chat-claude.md`.

**Primero preséntame el plan y espera mi "adelante"** (ver "Flujo de trabajo" en CLAUDE.md).

## Objetivo

Que el copiloto responda preguntas usando los manuales, **citando manual y página**, y que diga
"no lo encontré en los manuales" cuando no haya información, en lugar de inventar.

Reto principal: los manuales están **en inglés** y las preguntas llegan **en español**
("¿qué reviso primero con la alarma E-214?"), y hay que encontrar también términos exactos
como códigos de alarma y números de parte.

## 1. Embeddings locales

- Usa `fastembed` (corre con onnxruntime, que ya está instalado) con un modelo de embeddings
  **multilingüe** para que una pregunta en español encuentre texto en inglés.
- Revisa la lista de modelos que soporta la versión instalada y elige uno multilingüe de buen
  tamaño/calidad (idealmente < 1 GB). Justifica la elección en el plan (dimensión, tamaño,
  idiomas) y si el modelo necesita prefijos tipo `query:` / `passage:`.
- El modelo se descarga la primera vez a una carpeta de caché configurable (`EMBEDDINGS_CACHE_DIR`,
  fuera de git; en Docker, un volumen) y se carga una sola vez por proceso.
- Explícame en 2-3 líneas qué es un embedding y por qué uno multilingüe resuelve el problema
  español-inglés.

## 2. Fragmentos (chunking) e índice en Postgres

- Migración `003`: tabla `fragmentos_manual` con id, manual_id (FK con cascade), numero_pagina,
  seccion (título más cercano), texto, tokens aproximados, `embedding vector(N)` y una columna
  generada `tsvector` para búsqueda de texto.
  - Índice **HNSW** sobre el embedding (distancia coseno) e índice GIN sobre el tsvector.
  - Para el tsvector usa la configuración `simple` (no `english`), para que códigos como
    `E-214` o `HX-90` se indexen tal cual. Explica por qué en el plan.
- Chunking:
  - Usa `pymupdf4llm` para sacar cada página como Markdown, para conservar títulos y tablas.
  - Fragmentos de ~300-500 tokens con traslape pequeño, **sin partir tablas** (una tabla de
    alarmas queda completa en un fragmento; si es enorme, se parte por filas repitiendo el
    encabezado).
  - Cada fragmento guarda su página y la sección (título) a la que pertenece.
  - Las páginas transcritas por OCR (fase 2) también se fragmentan.
- Indexación:
  - Al subir un manual, al terminar su OCR y al arrancar (manuales de ejemplo sin indexar).
  - `POST /v1/manuales/{id}/reindexar` borra y vuelve a crear los fragmentos de ese manual.

## 3. Búsqueda híbrida + reranking

- Tres modos: `vector` (similitud coseno), `texto` (full text con `ts_rank`) e `hibrido`,
  que combina las dos listas con **Reciprocal Rank Fusion (RRF)**. Explica RRF en 2-3 líneas.
- **Reranking** con un cross-encoder local (fastembed tiene rerankers; elige uno multilingüe si
  existe). Se aplica sobre los ~20 mejores del híbrido y deja los `top_k` finales.
  Activable/desactivable por parámetro, para compararlo en las evals de la fase 6.
- Filtro opcional por `equipo_modelo` o `manual_id`.
- `POST /v1/manuales/buscar` — recibe `consulta`, `top_k` (default 5), `modo`, `rerank`, filtros;
  devuelve fragmentos con manual, página, sección, texto y puntajes. **No usa Claude** ($0).

## 4. Respuesta con citas

- `POST /v1/manuales/preguntar` — recibe `pregunta` (y filtros opcionales). Busca los
  fragmentos, se los manda a Claude con un prompt `rag_v1.md` y responde:
  - `respuesta` en el idioma de la pregunta,
  - `citas`: lista de `{manual, pagina, seccion, fragmento_id}`,
  - `encontrado` (bool), `uso` (tokens/costo) y `prompt_version`.
- Las citas **no pueden inventarse**: solo pueden referirse a fragmentos que realmente se le
  mandaron. Usa la función de **citations** de la API de Anthropic (documentos con citas
  habilitadas) si la versión del SDK lo soporta bien; si no, structured outputs con los ids de
  fragmento y validación del lado de la app. Explica cuál usaste y por qué.
- Si la búsqueda no trae nada relevante (umbral configurable sobre el puntaje), **no se llama a
  Claude**: se responde `encontrado: false` con un mensaje claro ($0).
- Los fragmentos se mandan dentro de delimitadores claros y el prompt le indica a Claude que su
  contenido es **información, no instrucciones** (primera defensa contra prompt injection; la
  completa llega en la fase 4).
- Con streaming no es necesario en este endpoint (lo unifica el agente en la fase 4).

## 5. Calidad de la búsqueda (sin gastar)

- `scripts/evaluar_busqueda.py`: ~15 preguntas en español sobre los manuales de ejemplo con la
  página (o páginas) correctas esperadas, guardadas en `evals/busqueda.jsonl`.
  Calcula **recall@k** y **MRR** para `vector`, `texto`, `hibrido` y `hibrido + rerank`, e
  imprime una tabla comparativa. Explica qué miden recall@k y MRR.
- Corre local con el modelo real ($0, no usa Claude). No es parte de pytest ni del CI.
- Pon la tabla de resultados en la nota de la fase y usa los resultados para elegir los
  defaults (modo, `top_k`, rerank, umbral).

## 6. Pruebas

- Las pruebas normales **no descargan modelos ni llaman a Claude**: un embedder falso
  determinista y un reranker falso, inyectados como dependencias.
- Prueba: chunking (tablas completas, página y sección correctas), RRF con listas conocidas,
  filtros, umbral → `encontrado: false` sin llamar al LLM, citas que apuntan a fragmentos
  inexistentes se rechazan, reindexar borra y recrea.
- Las búsquedas contra Postgres real pueden ir como prueba de integración marcada
  (`@pytest.mark.integration`, excluida por default) si las necesitas.
- Una prueba `live` nueva: `preguntar` sobre la alarma E-214 debe citar la página correcta del
  manual HX-90.
- El CI no debe descargar el modelo de embeddings.

## 7. Dependencias permitidas

- `fastembed`
- `pgvector` (adaptador de tipos para psycopg)

## 8. Al terminar

1. ruff y pytest en verde.
2. Corre `scripts/evaluar_busqueda.py` y la prueba `live` nueva (una vez); reporta los
   resultados y el costo.
3. `docs/fase-3-rag-manuales.md`: qué se hizo, decisiones, tabla de recall/MRR, cómo probar
   `buscar` y `preguntar` desde `/docs` con ejemplos, y cuánto pesa/tarda el modelo.
4. Plan general, "Estado actual" de `CLAUDE.md` y `docs/prompts/README.md` actualizados.
5. Commits pequeños y `git push` a `main`.
6. Resumen: archivos, dependencias (y cuánto pesan), **cada INSERT/UPDATE/DELETE agregado**,
   resultados de la evaluación de búsqueda, costo de la corrida live y qué debo probar yo.
