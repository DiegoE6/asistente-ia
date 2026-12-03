# Fase 5 — Multi-agente con LangGraph

Lee antes: `CLAUDE.md`, `docs/00-plan-general.md` y las notas de las fases 1 a 4.

**Primero preséntame el plan y espera mi "adelante"** (ver "Flujo de trabajo" en CLAUDE.md).

## 0. Pendientes de la fase 4 (hacer primero, commits aparte)

1. **Hueco de memoria en el SQL del agente.** Esta consulta pasa las tres capas y usa ~1 GB de
   RAM: `select length(printf('%.*c', 1000000000, 'x'))`. No escribe nada, pero varias así
   (por ejemplo, inducidas por prompt injection) tumban el servidor.
   - En la conexión del agente usa `conn.setlimit(sqlite3.SQLITE_LIMIT_LENGTH, ...)` (por ejemplo
     1 MB, configurable) para que ninguna cadena o blob pase de ese tamaño, venga de `printf`,
     `replace`, `group_concat` o lo que sea. Revisa si conviene bajar otros límites
     (`SQLITE_LIMIT_SQL_LENGTH`, `SQLITE_LIMIT_COMPOUND_SELECT`).
   - Agrega al red team: `printf` con ancho gigante, `replace` encadenado, `group_concat` sobre un
     CTE recursivo grande. Deben fallar rápido y sin pasar de unos MB de memoria.
2. **Aviso de Node 20 en el CI:** actualiza las actions de `.github/workflows/ci.yml` a las
   versiones actuales que ya no usan Node 20.

## Objetivo

Reorganizar el agente como un **sistema multi-agente orquestado con LangGraph**, que es lo que
piden varias vacantes (LangGraph, multi-agent orchestration), **sin perder** lo de la fase 4:
seguridad del SQL, citas nativas, presupuesto de costo, memoria y human-in-the-loop.

El agente de la fase 4 (`/v1/agente`) **se queda como está**. El nuevo vive en `/v2/agente`, para
comparar los dos en las evals de la fase 6 (exactitud, costo y latencia).

Explícame en 2-3 líneas qué es LangGraph, qué es un `StateGraph` y qué ventaja tiene frente al
ciclo hecho a mano.

## 1. El grafo

```
            ┌─► agente_manual ────┐
entrada ─► router ─► agente_historial ─┼─► sintesis ─► revision_salida ─► fin
            └─► agente_ordenes ─► (interrupt: aprobación humana)
            └─► fuera_de_tema ───────────────────────────────────────────► fin
```

- **`router`**: clasifica la pregunta con una **salida estructurada** barata (Haiku, effort bajo):
  `{intenciones: [manual | historial | orden], equipo_codigo?, fuera_de_tema: bool}`. Una pregunta
  puede tener varias intenciones.
- **Ejecución en paralelo**: si la pregunta necesita manual **e** historial ("¿es normal que la
  EX-03 se bote con E-214? ¿qué hago?"), los dos agentes corren **al mismo tiempo** (fan-out) y
  la síntesis espera a ambos (fan-in). Explica cómo lo hace LangGraph.
- **Sub-agentes especializados**, cada uno con **solo sus herramientas** (principio de mínimo
  privilegio):
  - `agente_manual`: `buscar_manual`.
  - `agente_historial`: `describir_historial` y `consultar_historial` (mismas tres capas + el
    límite nuevo).
  - `agente_ordenes`: prepara la orden; **no la guarda** hasta la aprobación humana.
  Cada sub-agente reutiliza el ciclo de tool use de la fase 4 con su lista de herramientas,
  su prompt (`agente_manual_v1.md`, etc.) y su propio límite de iteraciones.
- **`sintesis`**: arma la respuesta final con los hallazgos de los sub-agentes, conservando las
  citas de manual y las consultas SQL.
- **`revision_salida`** (guardrail): verifica en código que la respuesta tenga fuente (cita o SQL)
  cuando afirma datos concretos; si no, la marca con una advertencia.

## 2. Human-in-the-loop con `interrupt`

- Cuando `agente_ordenes` prepara una orden, el grafo se **pausa con `interrupt()`** y el SSE
  manda un evento `aprobacion_requerida` con la orden propuesta.
- `POST /v2/agente/{conversacion_id}/reanudar` con `{aprobado: bool, resuelto_por, comentario?}`
  reanuda el grafo desde donde se quedó:
  - aprobado → la orden se guarda en `ordenes_borrador` como `confirmada`, con `resuelto_por`;
  - rechazado → se guarda como `descartada` (queda el registro) y el agente lo reconoce.
- La defensa de intención de la fase 4 (el usuario tiene que haber pedido la orden) se mantiene
  antes del interrupt.
- Explica en 2-3 líneas cómo `interrupt` + checkpointer permiten pausar y reanudar.

## 3. Estado y memoria

- **Checkpointer de Postgres** de LangGraph, para persistir el estado del grafo por
  `thread_id` = `conversacion_id` (pausas, reanudaciones y memoria entre turnos).
- Decide y justifica si la memoria de conversación de la fase 4 (`conversaciones`/`mensajes`) se
  reutiliza, o si el checkpointer la sustituye para `/v2`. Respeta la regla del thinking que
  encontraste en la fase 4 (no reenviar thinking de turnos anteriores, recortar por turnos).
- Presupuesto de costo **por pregunta para todo el grafo** (suma de todos los nodos), configurable.

## 4. Claude dentro de los nodos

- Decide entre llamar al **SDK de Anthropic directo** dentro de los nodos (reutilizando lo de las
  fases 2-4) o usar `langchain-anthropic`. Criterio: que sigan funcionando las **citas nativas**
  (`search_result`), el thinking y el cálculo de costo. Verifica contra la versión instalada y
  justifica. Si `langchain-anthropic` no aporta algo concreto, no lo uses.

## 5. Endpoint y streaming

- `POST /v2/agente` por SSE con los **mismos eventos** que `/v1` más:
  `nodo` (qué nodo empieza/termina, para ver el recorrido del grafo) y `aprobacion_requerida`.
- `GET /v2/agente/grafo`: el diagrama del grafo en Mermaid (LangGraph lo genera). Pon ese
  diagrama también en la nota de la fase.

## 6. Pruebas

- **Sin API real:** fakes para el router y los sub-agentes. Prueba:
  - el ruteo de cada tipo de pregunta (incluida fuera de tema, sin llamar a sub-agentes),
  - que la rama mixta corra **en paralelo** (por ejemplo, con dos fakes que esperan y medir que el
    tiempo total sea ~el de uno),
  - que cada sub-agente solo vea sus herramientas,
  - interrupt → reanudar aprobado / rechazado, y reanudar una conversación que no está pausada (409),
  - presupuesto total del grafo,
  - guardrail de salida.
- **Integration:** el checkpointer contra Postgres, con base de pruebas o transacción revertida.
- **Live** (en `asistente_test`): las mismas 4 preguntas de la fase 4, ahora en `/v2`, más la
  mixta de E-214 (manual + historial). Reporta **costo, iteraciones y tiempo de v1 contra v2**
  en una tabla.

## 7. Dependencias permitidas

- `langgraph`
- `langgraph-checkpoint-postgres`
- `langchain-anthropic` **solo** si lo justificas en el plan (ver punto 4).

## 8. Al terminar

1. ruff y pytest en verde; CI sin avisos de Node 20.
2. Corre las live una vez; reporta la tabla v1 contra v2.
3. `docs/fase-5-multi-agente.md`: qué se hizo, diagrama Mermaid, por qué multi-agente, paralelo,
   interrupt, decisiones, cómo probar `/v2/agente` y `/reanudar`, y la tabla v1 contra v2.
4. Plan general, "Estado actual" de `CLAUDE.md` y `docs/prompts/README.md` actualizados.
5. Commits pequeños y `git push` a `main`.
6. Resumen: archivos, dependencias (y cuánto pesan), **cada INSERT/UPDATE/DELETE agregado**
   (incluidas las tablas que cree el checkpointer), costos y qué debo probar yo.
