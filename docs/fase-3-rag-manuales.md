# Fase 3 — RAG sobre los manuales

## Qué se hizo

El copiloto ya responde con los manuales y **cita manual y página**. Si los manuales no tienen
la respuesta, dice "No lo encontré en los manuales" en vez de inventar.

1. **Fragmentos e índice**: cada página se convierte en Markdown (`pymupdf4llm`), se divide en
   fragmentos y cada fragmento se guarda en Postgres con su vector (pgvector) y un índice de
   texto.
2. **`POST /v1/manuales/buscar`**: búsqueda `vector`, `texto` o `hibrido`, con reranking
   opcional y filtros por equipo o manual. No usa Claude ($0).
3. **`POST /v1/manuales/preguntar`**: busca, manda los fragmentos a Claude y responde con
   `citas` (manual, página, sección y fragmento).
4. **`POST /v1/manuales/{id}/reindexar`**: borra y vuelve a crear los fragmentos de un manual.
5. **Indexado automático**: al subir un manual, al terminar su OCR y al arrancar (los que falten).
6. **`scripts/evaluar_busqueda.py`**: mide la calidad de la búsqueda con preguntas de prueba.

```
app/rag/
  chunking.py     página en Markdown -> fragmentos (página, sección, texto, tokens)
  embeddings.py   modelos locales (fastembed) de embeddings y de reranking
  indexing.py     manual -> Markdown -> fragmentos -> vectores -> Postgres
  repository.py   guardar fragmentos; búsqueda vectorial y de texto en SQL
  search.py       modos, RRF, rerank, filtros y umbral
  answer.py       pregunta -> búsqueda -> Claude con citas -> respuesta validada
app/prompts/rag_v1.md
migrations/003_fragmentos_manual.sql
evals/busqueda.jsonl          preguntas de prueba con sus páginas correctas
scripts/evaluar_busqueda.py
tests/fake_rag.py             embedder, reranker y repositorio falsos (sin modelos)
tests/integration/            pruebas contra el Postgres real (excluidas por defecto)
```

## Conceptos nuevos

- **Embedding**: una lista de números (aquí 768) que representa el *significado* de un texto;
  textos que dicen lo mismo quedan cerca aunque usen otras palabras. Con un modelo
  **multilingüe**, "rodamiento" y "bearing" caen en la misma zona: una pregunta en español
  encuentra el párrafo en inglés sin traducir nada.
- **Búsqueda de texto (full text)**: encuentra términos exactos (`E-214`, `6316-C3`, `ISO VG 220`)
  que el vector entiende mal, porque para él un código es solo una cadena rara.
- **RRF (Reciprocal Rank Fusion)**: cada fragmento suma `1 / (60 + posición)` por cada lista en
  la que aparece. Gana lo que sale arriba en las dos búsquedas, sin tener que comparar puntajes
  de escalas distintas (similitud coseno contra `ts_rank`).
- **Reranker (cross-encoder)**: lee la pregunta y el fragmento *juntos* y da un puntaje. Es más
  preciso que comparar vectores, pero mucho más lento: solo se aplica a los ~20 candidatos.
  Su puntaje es un *logit* (cualquier número); se pasa por una **sigmoide** para tenerlo de 0 a 1.
- **recall@k**: en qué % de las preguntas la página correcta aparece entre los primeros k
  resultados. Dice si la información le llega a Claude.
- **MRR**: promedio de `1 / posición` del primer acierto (1.0 = siempre primero). Dice qué tan
  arriba llega.

## Modelos

| Modelo | Uso | Tamaño en disco | Dimensión | Por qué |
|---|---|---|---|---|
| `jinaai/jina-embeddings-v2-base-es` | Embeddings | 806 MB | 768 | Entrenado para español + inglés mezclados (nuestro caso); 8,192 tokens de contexto; no necesita prefijos `query:`/`passage:`; Apache 2.0 |
| `BAAI/bge-reranker-v2-m3-int8` | Reranking | 561 MB | — | Multilingüe, cuantizado a int8; Apache 2.0. El de Jina es licencia no comercial y los `ms-marco` solo inglés |

- Se descargan la primera vez a `EMBEDDINGS_CACHE_DIR` (default `.cache/modelos`, fuera de git;
  en Docker, el volumen `modelos`). Descarga: ~15 s cada uno con buena conexión.
- Carga: embeddings ~1.3 s ya descargado; reranker ~20 s la primera vez (con la descarga).
  Se cargan una vez por proceso, y el reranker solo la primera vez que una búsqueda lo pide.
- Velocidad en esta máquina (CPU de 8 núcleos, sin GPU): embedding de una pregunta ~40 ms;
  indexar un manual de 12 páginas ~10-15 s; **reranker ~1.1 s por candidato** (~20 s por
  búsqueda con 20 candidatos).
- RAM (estimado, no medido): ~1 GB con el modelo de embeddings, ~2 GB si además se carga el
  reranker.

## Decisiones

- **Chunking**: los fragmentos no cruzan de página (la cita de página es exacta). Cada título
  `#` o `##` empieza un fragmento y es su `seccion`; si una página empieza sin título, la sección
  sigue la de la página anterior. Hasta ~450 tokens con traslape de un párrafo corto. Una tabla
  nunca se parte; si sola no cabe, se parte por filas repitiendo el encabezado.
- **`pymupdf4llm` con `header=False`, `footer=False` y sin OCR propio**: quita el "Page 6" de cada
  página y no intenta OCR (lo hace Claude desde la fase 2). Se declaró explícito en
  `pyproject.toml` porque ahora se usa directo (antes llegaba solo como dependencia de pymupdf).
- **Texto del embedding con contexto**: se vectoriza `"{equipo} — {sección}\n{texto}"`; en la
  tabla se guarda solo el texto.
- **`tsvector` con la configuración `simple`**: `english` reduce a raíces ("bearings" → "bear")
  y quita palabras vacías, lo que no ayuda con preguntas en español; la búsqueda de texto está
  para términos exactos. **Hallazgo**: el parser de Postgres parte `E-214` en `'e'` y `'-214'`
  con cualquier configuración. Por eso la columna también indexa una copia con los guiones entre
  letras y números quitados (`e214`, `hx90`, `6316c3`), y la consulta se normaliza igual
  ("E-214", "e214" y "E 214" encuentran lo mismo). Los términos se unen con OR: con AND, las
  palabras en español de la pregunta harían que nunca coincidiera.
- **HNSW con filtros**: pgvector 0.8.7 (la imagen `pgvector/pgvector:pg17`) tiene
  `hnsw.iterative_scan`; con `strict_order`, un filtro por manual o equipo no deja menos de `k`
  resultados.
- **Citas con las *citations* de la API** (no structured outputs): cada fragmento va como bloque
  `search_result` con `source` = id del fragmento, y Claude devuelve citas que apuntan a esos
  bloques con el texto citado literal. Además la app valida cada cita (que el índice y el
  `source` correspondan a un fragmento enviado) y descarta las que no. Structured outputs no se
  puede combinar con citas, y no hace falta JSON.
- **Sin citas válidas → "No lo encontré en los manuales"**: el texto original de Claude se
  registra en el log (para las evals de la fase 6), porque cada respuesta debe mostrar su fuente.
- **Contra prompt injection**: los fragmentos van como bloques separados de la pregunta (que va
  entre `<pregunta>` y `</pregunta>`), y el prompt dice que su contenido es información, nunca
  instrucciones. La defensa completa llega en la fase 4.
- **Indexado al arrancar, síncrono, con logs**: se ve la descarga del modelo y cada manual
  indexado. La app ahora configura el logger `app` en nivel INFO (antes esos mensajes, incluido
  el costo de cada llamada de la fase 2, no se mostraban).
- **Descarga sin `hf-xet`**: el descargador nuevo de Hugging Face se quedó trabado a la mitad
  (197 MB) en Windows; con la descarga HTTP normal el modelo bajó en 14 s. La app pone
  `HF_HUB_DISABLE_XET=1` salvo que lo definas tú.
- **Si el modelo no se puede cargar** (sin internet la primera vez): la app arranca igual;
  `buscar`/`preguntar`/`reindexar` responden 503, y subir un manual funciona pero queda sin
  indexar hasta el siguiente arranque o un `reindexar`.
- **`preguntar` sin streaming**: lo unifica el agente de la fase 4. `/v1/chat` sigue sin RAG.

## Evaluación de la búsqueda

`evals/busqueda.jsonl`: 9 preguntas literales (usan términos del manual o códigos), 10
coloquiales (como hablaría un técnico, sin las palabras del manual: "el motor de la extrusora
truena y se calienta", "se dispara el compresor cada rato") y 3 sin respuesta en los manuales.
Un acierto es la página correcta del equipo correcto. Se pidieron 10 resultados por pregunta.

**Todas (19 preguntas con respuesta)**

| Modo | recall@1 | recall@3 | recall@5 | MRR | ms/consulta |
|---|---|---|---|---|---|
| vector | 0.63 | 0.89 | 0.95 | 0.76 | 40 |
| texto | 0.37 | 0.42 | 0.53 | 0.42 | 1 |
| hibrido | 0.68 | 0.89 | **1.00** | 0.79 | 38 |
| hibrido + rerank | 0.84 | 0.95 | **1.00** | **0.91** | 20,395 |

**Literales (9)**

| Modo | recall@1 | recall@3 | recall@5 | MRR |
|---|---|---|---|---|
| vector | 0.67 | 1.00 | 1.00 | 0.81 |
| texto | 0.67 | 0.78 | 0.89 | 0.76 |
| hibrido | 0.78 | 1.00 | 1.00 | 0.87 |
| hibrido + rerank | 1.00 | 1.00 | 1.00 | 1.00 |

**Coloquiales (10)**

| Modo | recall@1 | recall@3 | recall@5 | MRR |
|---|---|---|---|---|
| vector | 0.60 | 0.80 | 0.90 | 0.70 |
| texto | 0.10 | 0.10 | 0.20 | 0.12 |
| hibrido | 0.60 | 0.80 | 1.00 | 0.72 |
| hibrido + rerank | 0.70 | 0.90 | 1.00 | 0.82 |

Lectura:

- El **texto solo** sirve para literales (códigos) y casi nada para coloquiales: el técnico no
  usa las palabras del manual, y menos en inglés.
- El **vector solo** pierde una coloquial ("¿cuánta grasa le pongo a las chumaceras…?"); el
  **híbrido** la rescata y llega a recall@5 = 1.00 en los dos grupos.
- El **rerank** pone la página correcta más arriba (MRR 0.79 → 0.91) pero no cambia el recall@5,
  que es lo que importa para `preguntar` (Claude recibe los 5). Cuesta ~20 s por consulta en CPU.

**Umbral** (mejor puntaje de cada pregunta):

| Modo | Con respuesta (mínimo / mediana) | Sin respuesta (máximo) |
|---|---|---|
| hibrido (similitud coseno) | 0.328 / 0.498 | 0.395 |
| hibrido + rerank (sigmoide) | 0.000513 / 0.035 | 0.000135 |

- Con coseno las dos poblaciones se traslapan: no hay un umbral limpio. El reranker sí las
  separa, aunque en números muy chicos (la sigmoide de sus logits para pregunta en español y
  texto en inglés es baja aun cuando acierta).

**Defaults elegidos**: `RAG_MODO=hibrido`, `RAG_TOP_K=5`, `RAG_RERANK=false`,
`RAG_UMBRAL_VECTOR=0.30` (por debajo del mínimo de las que sí tienen respuesta: prefiere no
perder respuestas; si pasa una pregunta sin respuesta, Claude responde "No lo encontré" y se
paga una llamada) y `RAG_UMBRAL=0.00025` para cuando se pide rerank (entre 0.000135 y 0.000513).
Son 22 preguntas: alcanza para elegir defaults, no para conclusiones finas. La fase 6 amplía las
evals.

## Escrituras que agrega esta fase

Todas sobre tablas de la app, nunca sobre el historial de la planta:

- Migración 003: `CREATE TABLE fragmentos_manual` con sus índices, y el `INSERT` en
  `schema_migrations` que ya hace el mecanismo de migraciones.
- Al indexar: `DELETE FROM fragmentos_manual WHERE manual_id = …` seguido de `INSERT INTO
  fragmentos_manual` (en lote), en la misma transacción.
- Borrar un manual (el `DELETE` ya existía) ahora también borra sus fragmentos por el
  `on delete cascade`.
- No hay `UPDATE` nuevos.

## Cómo probarlo

```bash
docker compose up -d db
uv run fastapi dev app/main.py   # la primera vez descarga el modelo (~800 MB) e indexa
```

En la consola se ve el avance: `Manuales por indexar: 3`, `Indexando 1/3: …`,
`Manual indexado: … (15 fragmentos en 9.0 s)`. Luego, en http://localhost:8000/docs:

**Buscar** — `POST /v1/manuales/buscar` ($0):

```json
{"consulta": "el motor de la extrusora truena y se calienta"}
```

Prueba también:

- `{"consulta": "E-214", "modo": "texto"}`: códigos exactos.
- `{"consulta": "cambio de aceite", "equipo_modelo": "HC-55"}`: filtro por equipo.
- `{"consulta": "el motor de la extrusora truena y se calienta", "rerank": true}`: la primera vez
  descarga el reranker (~560 MB); tarda ~20 s.

Cada resultado trae `pagina`, `seccion`, `texto` y `puntajes` (`vector`, `texto`, `rrf`,
`rerank`), y la respuesta trae `relevante`.

**Preguntar** — `POST /v1/manuales/preguntar` (usa Claude):

```json
{"pregunta": "¿Qué reviso primero con la alarma E-214?"}
```

La `respuesta` trae marcas `[1]`, `[2]` que corresponden a `citas` (manual, página, sección).
Prueba también una pregunta que no esté en los manuales (`"¿cómo calibro la báscula de
empaque?"`): `encontrado: false` y, si no pasó el umbral, `uso.costo_usd: 0`.

**Reindexar** — `POST /v1/manuales/{id}/reindexar` devuelve `{"fragmentos": N}` ($0).

**Pruebas**:

```bash
uv run pytest                          # 118 pruebas, sin modelos, sin Claude, sin Postgres
uv run pytest -m integration           # 4 pruebas contra el Postgres real
uv run pytest -m live -s               # API real (cuesta ~$0.002 en total)
uv run python -m scripts.evaluar_busqueda   # evaluación de la búsqueda ($0, ~8 min por el rerank)
```

## Costo

| Operación | Costo |
|---|---|
| `buscar`, `reindexar`, indexado y evaluación | $0 (todo local) |
| `preguntar` con Haiku 5.5 | ~$0.001 por pregunta (medido: 3,956 tokens de entrada, 1,541 de salida = $0.001166) |
| `preguntar` debajo del umbral | $0 (no llama a Claude) |

## Pendientes para fases siguientes

- Fase 4: el agente usa la búsqueda como herramienta, junto con las consultas al historial, y
  unifica el streaming; defensa completa contra prompt injection.
- Fase 6: más preguntas de evaluación, y evaluar las respuestas (no solo la búsqueda).
- Si el rerank se vuelve necesario: correrlo sobre menos candidatos o con GPU.
