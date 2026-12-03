# Fase 5: Multi-agente con LangGraph

## Qué se hizo

**Punto 0 (pendientes de la fase 4, en commits aparte):**

- **Hueco de memoria en SQLite.** Una consulta como `select printf('%.*c', 1e9, 'x')` pasaba
  la revisión (es un SELECT válido) y usaba ~1 GB de RAM. Ahora la conexión del agente baja
  los límites de SQLite con `conn.setlimit(...)`:

  | Límite | Valor |
  |---|---|
  | `SQLITE_LIMIT_LENGTH` (tamaño máximo de un valor) | 1 MB, `SQL_MAX_BYTES` |
  | `SQL_LENGTH` (largo del SQL) | 20,000 |
  | `COMPOUND_SELECT` | 50 |
  | `EXPR_DEPTH` | 200 |
  | `ATTACHED` | 0 |

  Una cadena gigante ahora falla al momento, con un mensaje en español.
  - **Pruebas de red team:** seis ataques de memoria.
  - **Prueba de memoria del proceso (solo Linux):** mide el pico (VmHWM) en un subproceso. En
    Linux bajó de 969 MB a 12 MB; en Windows, de 1654 MB a 45 MB.
- **CI sin Node 20:** `actions/checkout@v7` y `astral-sh/setup-uv@v10.4.2`.

**El grafo:**

- **`POST /v2/agente`:** mismo cuerpo y mismos eventos SSE que `/v1/agente`, más los eventos
  `nodo`, `aprobacion_requerida` y `revision`. `/v1/agente` no cambió por fuera: por dentro
  ahora usa el mismo ciclo de herramientas, extraído a `app/agent/tool_loop.py`.
- **`POST /v2/agente/{id}/reanudar`:** aprueba o rechaza la orden que dejó pausado el grafo.
- **`GET /v2/agente/grafo`:** el diagrama en Mermaid, generado por LangGraph.
- **Seis prompts versionados:** `router_v1`, `agente_manual_v1`, `agente_historial_v1`,
  `agente_ordenes_v1` y `sintesis_v1`, más el identificador del grafo, `multiagente_v1`.
- **Checkpointer en Postgres:** guarda el estado del grafo, así que una pausa sobrevive entre
  peticiones y la conversación recuerda turnos.
- **Presupuesto en dólares para todo el grafo:** 0.02 USD por pregunta, compartido entre los
  sub-agentes, incluso cuando corren en paralelo.
- **`revision_salida`:** un guardrail en código, sin Claude, que revisa la respuesta final.
- **Migración `005_borrador_comentario.sql`:** agrega la columna `comentario` a
  `ordenes_borrador`.

**Archivos nuevos:**
- `app/agent/tool_loop.py`;
- `app/graph/` (`state`, `deps`, `router`, `subagents`, `nodes`, `review`, `build`,
  `stream`, `checkpoint`);
- `app/routers/agent_v2.py`;
- los cinco prompts;
- `tests/fake_graph.py`, `tests/test_graph.py`, `tests/test_graph_review.py`;
- `tests/integration/test_checkpointer_pg.py`, `tests/live/test_graph_live.py`.

## Conceptos nuevos

**LangGraph y `StateGraph`.** LangGraph es una librería para armar flujos de agentes como un
grafo. Los nodos son funciones de Python; las aristas dicen qué nodo sigue. Todos los nodos
leen y escriben un **estado compartido** (`GraphState`, un `TypedDict`). Cada nodo regresa
solo las llaves que cambia, y LangGraph las mezcla en el estado.

**Reductores.** En `GraphState`, `hallazgos: Annotated[list, operator.add]` le dice a LangGraph
cómo mezclar: si dos nodos escriben `hallazgos` en el mismo paso, las listas se **suman** en
lugar de que una pise a la otra. Así juntan sus resultados el manual y el historial.

**Paralelo.** `add_conditional_edges("router", route_after_router, ...)` llama a una función que
decide a dónde seguir. Si regresa una **lista** (`["agente_manual", "agente_historial"]`),
LangGraph corre esos nodos en el mismo paso, cada uno en su hilo. La síntesis corre en el paso
siguiente, cuando terminaron todos los que se activaron (*fan-in*). Una prueba con retrasos
falsos de 1 s por rama confirma que el paso dura ~1 s y no 2.

**`interrupt` y checkpointer.** `interrupt(valor)` detiene el grafo a medio nodo y regresa
`valor` a quien lo llamó. El checkpointer guarda el estado en Postgres después de cada paso.
Para seguir, otra petición llama al grafo con `Command(resume=...)` y el mismo `thread_id`:
LangGraph carga el estado y **vuelve a correr el nodo pausado desde el principio**, y esta vez
`interrupt` regresa la respuesta de la persona. Por eso el nodo `aprobacion` no llama a Claude
(se repetiría el gasto) y su INSERT es idempotente.

**`Runtime` y contexto.** Lo que no es estado (el cliente de Claude, los repositorios, el
presupuesto) viaja en `GraphDeps`, que LangGraph pasa a cada nodo como `runtime.context`. No se
guarda en el checkpoint.

## El grafo

Este es el diagrama que regresa `GET /v2/agente/grafo` (pégalo en <https://mermaid.live>). Las
flechas punteadas son condicionales.

```mermaid
graph TD;
	__start__([<p>__start__</p>]):::first
	entrada(entrada)
	router(router)
	agente_manual(agente_manual)
	agente_historial(agente_historial)
	fuera_de_tema(fuera_de_tema)
	sintesis(sintesis)
	agente_ordenes(agente_ordenes)
	aprobacion(aprobacion)
	revision_salida(revision_salida)
	__end__([<p>__end__</p>]):::last
	__start__ --> entrada;
	agente_historial --> sintesis;
	agente_manual --> sintesis;
	agente_ordenes -.-> aprobacion;
	agente_ordenes -.-> revision_salida;
	aprobacion --> revision_salida;
	entrada --> router;
	router -.-> agente_historial;
	router -.-> agente_manual;
	router -.-> fuera_de_tema;
	router -.-> sintesis;
	sintesis -.-> agente_ordenes;
	sintesis -.-> revision_salida;
	fuera_de_tema --> __end__;
	revision_salida --> __end__;
	classDef default fill:#f2f0ff,line-height:1.2
	classDef first fill-opacity:0
	classDef last fill:#bfb6fc
```

| Nodo | Qué hace | ¿Llama a Claude? |
|---|---|---|
| `entrada` | Limpia los campos del turno anterior (`Overwrite`) y conserva la memoria | No |
| `router` | Salida estructurada (`json_schema`): intenciones (`manual`, `historial`, `orden`), equipo, fuera de tema y la pregunta reescrita con la memoria. Si el JSON no sirve, pregunta al manual y al historial | Sí, 1 vez |
| `agente_manual` | Ciclo de herramientas con solo `buscar_manual`; recibe el modelo del equipo leído de la base | Sí, hasta 3 iteraciones |
| `agente_historial` | Solo `describir_historial` y `consultar_historial` (las tres capas de solo lectura de la fase 4) | Sí, hasta 5 |
| `fuera_de_tema` | Respuesta fija | No |
| `sintesis` | Junta los hallazgos y escribe la respuesta. Los fragmentos del manual vuelven a mandarse como `search_result`, así que las citas son nativas | Sí, siempre 1 |
| `agente_ordenes` | Solo `proponer_orden`, que valida y guarda la propuesta en el estado sin escribir en la base. Recibe el diagnóstico de la síntesis | Sí, hasta 3 |
| `aprobacion` | `interrupt` con la propuesta; al reanudar hace el INSERT como `confirmada` o `descartada` | No |
| `revision_salida` | Guardrail en código (ver abajo) | No |

**Mínimo privilegio.** Cada sub-agente solo ve sus herramientas. Si Claude pide una que no está
en su lista, el ciclo responde "No existe la herramienta X" y no la ejecuta. El agente del
historial no puede proponer órdenes, y el de órdenes no puede consultar SQL.

### Eventos SSE nuevos

| Evento | Datos |
|---|---|
| `nodo` | `{"nodo", "fase": "inicio"/"fin"/"pausa", "ms"}` |
| `herramienta`, `resultado`, `sql` | Los de `/v1`, más `agente` (`manual`, `historial` u `ordenes`) |
| `aprobacion_requerida` | `{"conversacion_id", "propuesta": {...}}` |
| `revision` | `{"con_fuente", "datos_concretos", "numeros_revisados", "numeros_verificados", "numeros_no_verificados", "advertencias"}` |
| `uso` | Como en `/v1`, más `por_nodo` (costo e iteraciones de cada nodo). `stop_reason` puede ser `end_turn`, `esperando_aprobacion`, `presupuesto` o `error` |

## Por qué multi-agente

- **Mínimo privilegio:** cada agente tiene menos herramientas, y por tanto menos superficie
  para prompt injection. Un fragmento malicioso de un manual llega a un agente que no puede
  consultar SQL ni crear órdenes.
- **Paralelo:** el manual y el historial no dependen uno del otro.
- **Prompts cortos y enfocados:** cada sub-agente tiene uno, y se pueden evaluar y versionar
  por separado (fase 6).
- **Pausa con aprobación integrada al flujo:** con `interrupt` + checkpointer, la orden se
  aprueba a media conversación y el grafo sigue, en lugar de quedar como un borrador suelto.

El costo y la latencia salen peor que en `/v1` (ver la tabla). Es un trade-off a medir en las
evals, no una mejora gratis.

## Decisiones

- **SDK de Anthropic directo, sin `langchain-anthropic`.** Los nodos llaman al mismo
  `tool_loop` que `/v1`. Así se conservan:
  - las citas nativas (`search_result`);
  - el cálculo de costo;
  - el plan B ante errores;
  - los dobles de prueba con guion.

  `langchain-anthropic` sí soporta citas, pero habría obligado a reescribir todo eso. LangGraph
  solo orquesta.
- **El agente de órdenes va DESPUÉS de la síntesis.** Así propone la orden con el diagnóstico
  ya hecho (`<diagnostico>`) y la persona ve la explicación antes de aprobar.
- **La síntesis siempre llama a Claude**, aunque solo haya un hallazgo. Es la que escribe en el
  tono del usuario y la que cita.
- **A la síntesis llegan los fragmentos, no la nota del agente del manual.** En la primera
  corrida live la síntesis parafraseaba la nota del agente y la respuesta salía sin citas.
  Ahora:
  - del manual solo recibe los `search_result`;
  - su prompt exige citar todo lo que diga del manual;
  - el agente del manual recibe el modelo del equipo (EX-03 es HX-90), leído en solo lectura
    de la base activa, para filtrar la búsqueda.
- **Presupuesto compartido.** Un solo `Budget` con candado (`threading.Lock`) para todo el
  grafo, porque dos hilos pueden sumar gasto al mismo tiempo. Si se agota:
  - el sub-agente que no ha empezado se salta y deja un hallazgo "no se consultó";
  - la síntesis responde con lo que haya.

  Al reanudar, el presupuesto arranca con lo ya gastado en esa pregunta.
- **Memoria.** Vive en el estado (`turnos`), dentro del checkpoint:
  - se guardan los últimos 10 turnos;
  - al router y a la síntesis solo van los últimos 3 (`GRAFO_MEMORIA_TURNOS`), recortados a
    600 caracteres;
  - solo va texto: nunca thinking ni resultados de herramientas.

  La tabla `mensajes` sigue recibiendo la pregunta y la respuesta final, como en `/v1`.
- **Un turno a la vez por conversación.** `pg_try_advisory_lock` sobre el id de la
  conversación. Si otra petición tiene el candado, responde 409. Si hay una orden esperando
  aprobación, `/v2/agente` también responde 409 hasta que se use `/reanudar`.
- **La propuesta pausada vive solo en el checkpoint.** `ordenes_borrador` solo recibe la orden
  ya resuelta, con `on conflict (id) do nothing`: si el nodo se repite, no se duplica.

### `revision_salida`

La revisión nunca bloquea: agrega "⚠️ Revisión automática: …" al final de la respuesta y manda
el evento `revision`.

1. **¿Tiene fuente?** Si la respuesta da datos concretos (números o códigos como E-214) sin
   una cita del manual ni una consulta SQL, se marca.
2. **¿De dónde salen los números?** Cada número de la respuesta se busca en:
   - los resultados de las herramientas (filas, fragmentos, esquema);
   - la pregunta;
   - la fecha;
   - la orden.

   Se normalizan formatos (`2,000` = `2000`, `0,8` = `0.8`). Se ignoran:
   - los enteros del 0 al 10 (pasos, "2 veces");
   - los ids;
   - las marcas de cita `[1]`.

   El evento dice cuántos números se revisaron y cuáles no se encontraron, para las evals de
   la fase 6.

## Costo y tiempo: v1 contra v2

Corrida live del 3 de diciembre de 2026, en `asistente_test`, con Haiku 5.5. Cada pregunta se
hizo una vez en cada versión, en conversaciones nuevas.

| Pregunta | v1 costo | v1 iter. | v1 seg | v2 costo | v2 iter. | v2 seg |
|---|---|---|---|---|---|---|
| E-214 en EX-03 | $0.005742 | 4 | 14.6 | $0.009932 | 9 | 23.3 |
| Correctivas EX-03 2026 | $0.001398 | 3 | 2.4 | $0.001550 | 5 | 7.2 |
| Abrir OT para EX-03 (con aprobación) | $0.002994 | 3 | 9.0 | $0.001221 | 4 | 7.4 |
| Fuera de tema | $0.000342 | 1 | 0.9 | $0.000160 | 1 | 1.2 |
| Mixta E-214 (manual + historial) | $0.003458 | 3 | 11.9 | $0.008899 | 9 | 25.2 |
| **Total** | **$0.013934** | 14 | 38.9 | **$0.021762** | 28 | 64.3 |

En v2, "iteraciones" suma las llamadas a Claude de todos los nodos.

Desglose de v2 en la pregunta mixta:

| Nodo | Costo | Iteraciones | Tiempo |
|---|---|---|---|
| `router` | $0.000173 | 1 | 1.7 s |
| `agente_manual` (en paralelo) | $0.001513 | 2 | 8.3 s |
| `agente_historial` (en paralelo) | $0.004795 | 5 | 12.1 s |
| `sintesis` | $0.002418 | 1 | 11.1 s |

En la revisión, los 20 números de la respuesta se verificaron.

**Lectura honesta:**
- v2 es **más barato** donde el router ahorra trabajo:
  - fuera de tema: solo el router, con respuesta fija;
  - abrir una OT: el agente de órdenes no consulta el historial.
- v2 es **más caro y más lento** en preguntas con manual. El router y la síntesis son llamadas
  extra, y cada sub-agente vuelve a descubrir el esquema o a buscar.
- El paralelo ahorra el tiempo de la rama más corta, pero la síntesis larga (~11 s, escribe
  toda la respuesta) se lo come.
- El prompt caching y el ruteo por modelo de la fase 7 son la palanca natural.

**Costos de esta fase:**
- primera corrida live: $0.0327 (la mixta falló por falta de citas);
- corrida después del arreglo: $0.0357, las 5 pasan;
- la fase gastó en total ~$0.07 USD.

## Escrituras que agrega esta fase

Nada escribe sobre la base de la planta: el agente del historial y `equipment_model` la abren
con `mode=ro`.

| Dónde | Sentencia | Cuándo |
|---|---|---|
| `migrations/005_borrador_comentario.sql` | `ALTER TABLE ordenes_borrador ADD COLUMN comentario text`; `INSERT` en `schema_migrations` | Al arrancar, una vez |
| `setup_checkpointer` (librería `langgraph-checkpoint-postgres`) | `CREATE TABLE` `checkpoint_migrations`, `checkpoints`, `checkpoint_blobs`, `checkpoint_writes`; `CREATE INDEX CONCURRENTLY`; `ALTER TABLE`; `INSERT` en `checkpoint_migrations` | Al arrancar; idempotente |
| `PostgresSaver.put` / `put_writes` | `INSERT ... ON CONFLICT DO UPDATE/NOTHING` (upserts) en `checkpoints`, `checkpoint_blobs`, `checkpoint_writes` | Después de cada paso del grafo |
| `ConversationRepository.create` | `INSERT INTO conversaciones` (con `prompt_version = 'multiagente_v1'`) | `/v2/agente` sin `conversacion_id` |
| `ConversationRepository.append` | `INSERT INTO mensajes`: la pregunta y la respuesta final | Cada turno de `/v2` (la respuesta, solo si el grafo terminó) |
| `DraftRepository.create_resolved` | `INSERT INTO ordenes_borrador ... ON CONFLICT (id) DO NOTHING`, ya como `confirmada` o `descartada`, con `resuelto_en`, `resuelto_por` y `comentario` | Al reanudar con `/reanudar` |
| Librería (no la llama la app) | `PostgresSaver.delete_thread`, `prune` y `copy_thread` hacen `DELETE`/`UPDATE` en las tablas del checkpointer | Solo en las pruebas (abajo) |
| `tests/integration/test_checkpointer_pg.py` | `CREATE DATABASE asistente_test` (si no existe), las escrituras de arriba y `delete_thread` al final para limpiar | Solo con `-m integration` |
| `tests/live/test_graph_live.py` | Las mismas escrituras en `asistente_test` (conversaciones, mensajes, checkpoints y una orden `confirmada`) | Solo con `-m live` |

## Cómo probarlo

```bash
docker compose up -d db
uv run fastapi dev app/main.py
```

**Una pregunta mixta** (`-N` muestra los eventos conforme llegan; fíjate en los dos `nodo`
de inicio de `agente_manual` y `agente_historial`, seguidos):

```bash
curl -N -X POST http://localhost:8000/v2/agente \
  -H "Content-Type: application/json" \
  -d '{"mensaje": "¿Es normal que la EX-03 se bote con la alarma E-214? ¿Qué hago?"}'
```

**Una orden con aprobación.** El stream termina con `aprobacion_requerida` y `uso` con
`stop_reason: "esperando_aprobacion"`:

```bash
curl -N -X POST http://localhost:8000/v2/agente \
  -H "Content-Type: application/json" \
  -d '{"mensaje": "Ábreme una OT correctiva para EX-03 por vibración alta con la alarma E-214, prioridad alta."}'
```

Con el `conversacion_id` de ese evento, aprueba (o pon `"aprobado": false` para rechazar):

```bash
curl -N -X POST http://localhost:8000/v2/agente/<conversacion_id>/reanudar \
  -H "Content-Type: application/json" \
  -d '{"aprobado": true, "resuelto_por": "Ana", "comentario": "Hacerlo en el paro del viernes"}'

curl "http://localhost:8000/v1/ordenes-borrador?estado=confirmada"
```

Si preguntas otra cosa en esa conversación antes de reanudar, la respuesta es 409.

**El diagrama:** `curl http://localhost:8000/v2/agente/grafo`.

En Windows PowerShell usa `curl.exe` y escapa las comillas del JSON, o prueba desde `/docs`.

**Pruebas:**

```bash
uv run pytest                                   # Claude con guion por agente, checkpointer en memoria
uv run pytest -m integration                    # checkpointer real: pausa en una conexión, reanuda en otra
uv run pytest -m live -s tests/live/test_graph_live.py   # v1 contra v2 con la API real, ~0.04 USD
```

## Limitaciones conocidas

- **Las órdenes pendientes de aprobación no se pueden listar todavía.** Viven solo en el
  checkpoint de su conversación, así que hay que conocer el `conversacion_id`. Se resolverá en
  la fase 10, con el frontend.
- **El checkpoint crece** con cada paso: no se podan hilos viejos. Una tarea de limpieza
  (`prune`) queda pendiente; todavía no está en el plan.
- **Falsos positivos de la revisión.** En una orden aprobada, la respuesta no lleva cita ni
  SQL (su fuente es la orden que aprobó la persona), y el nivel 1 la marca de todos modos. El
  nivel 2 también puede marcar números que Claude calculó bien (sumas, porcentajes). Por eso
  la revisión solo advierte; las evals de la fase 6 medirán qué tan seguido pasa.
- **v2 cuesta más y tarda más** que v1 en preguntas con manual (ver la tabla).
- **La memoria guarda texto, no herramientas.** Si un turno se apoya en un resultado de SQL
  anterior, el agente vuelve a consultar.
