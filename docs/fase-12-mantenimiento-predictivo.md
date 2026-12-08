# Fase 12 — Mantenimiento predictivo (riesgo de falla)

El copiloto ahora estima **qué equipo conviene revisar primero**: la probabilidad de que se abra
una orden correctiva en los próximos 14 días, con nivel (bajo, medio, alto) y lo que está fuera
de lo normal en cada equipo. Es ML clásico con Pandas y Scikit-learn, evaluado contra reglas
simples. El detalle del modelo, sus métricas y sus límites están en la
[model card](modelo-riesgo.md).

> **Los datos de sensores son SIMULADOS.** Las métricas dicen qué tan bien aprende el patrón que
> puso el generador, no cómo le iría en una planta real.

## Qué se hizo

| Pieza | Archivos |
|---|---|
| Lecturas de sensores simuladas | `scripts/generar_sensores_ejemplo.py` → tabla `lecturas_sensores` en `data/ejemplo/planta.sqlite` |
| Variables, etiqueta y evaluación | `app/predictive/features.py`, `app/predictive/evaluation.py` |
| Entrenamiento reproducible | `scripts/entrenar_riesgo.py` → `app/predictive/artefactos/riesgo_v1.{joblib,json}` y `riesgo_v1_metricas.md` |
| Carga segura y predicción | `app/predictive/model.py`, `app/predictive/predict.py`, `app/predictive/service.py` |
| Herramienta del agente v1 | `app/agent/tools/risk.py` (`riesgo_de_falla`), prompt `app/prompts/agente_v2.md` |
| MCP | `riesgo_de_falla` en `app/mcp/server.py` (solo lectura) |
| API | `GET /v1/riesgo` en `app/routers/risk.py` (permiso `lectura`) |
| Interfaz | página `/riesgo` (`web/components/risk/`), bloque de fuente en el chat (`web/components/chat/risk-block.tsx`) |
| Evals | categoría `riesgo` (5 casos) en `evals/casos.jsonl` y sus revisiones en `scripts/evals/metricas.py` |
| Documentación | [modelo-riesgo.md](modelo-riesgo.md) (model card) y esta nota |

## 1. Datos de sensores

`uv run python -m scripts.generar_sensores_ejemplo` agrega `lecturas_sensores`: una lectura por
equipo y día del 2024-12-01 al 2026-11-30 (15 × 730 = **10,950 filas**), con semilla fija 1212.

- Coherente con el historial: antes de ~65 % de las correctivas sube el sensor de la causa
  durante 3 a 20 días; ~35 % llegan sin aviso; hay rampas que no terminan en falla, ruido,
  temporada y deriva.
- Las 6 tablas existentes conservan sus filas exactas (15, 16, 10, 60, 580 y 649). El script lo
  comprueba dentro de la transacción y no guarda nada si cambian; una prueba lo vuelve a revisar.
- Tamaño de la base: **220 KB → 1,196 KB**.
- `generar_planta_ejemplo` ahora avisa que hay que correr este script después (crea la base desde
  cero).

## 2. Sin fuga de datos

- **Etiqueta estricta:** correctiva abierta entre *t+1* y *t+14*. La del mismo día no cuenta.
- Se excluyen los días con una correctiva abierta y los últimos 14 días (etiqueta incompleta).
- **El paro no filtra la etiqueta:** las horas de paro se reparten desde la hora en que se abrió
  la orden hacia adelante. Una prueba lo verifica en `downtime_by_day` y en las lecturas
  generadas: las horas hasta el día *t* son idénticas con y sin una falla con paro en *t+1*.
- **Prueba anti-fuga automática** (`tests/test_risk_features.py`): se altera TODO lo posterior al
  corte (lecturas al azar, horas en cero, órdenes borradas y una correctiva nueva en *t+1* con
  paro), y las variables del día de corte deben quedar idénticas, en tres fechas distintas.
- División por tiempo con brechas de 14 días; la prueba se mira una sola vez.

## 3. Resultados

Fallas (eventos, no filas): **169** en entrenamiento, **46** en validación y **40** en prueba.
Intervalos del 95 % por bootstrap de semanas (1000 remuestreos).

| Método (prueba) | PR-AUC [IC 95 %] | Precision@3 [IC 95 %] | ROC-AUC | Brier |
|---|---|---|---|---|
| **Gradient boosting calibrado (elegido)** | **0.432** [0.363, 0.501] | **0.426** [0.337, 0.512] | 0.621 | 0.1802 |
| Regresión logística | 0.386 [0.340, 0.439] | 0.379 [0.337, 0.439] | 0.585 | 0.2402 |
| Regla de vibración | 0.293 [0.240, 0.377] | 0.291 [0.201, 0.394] | 0.499 | — |
| Días desde la última correctiva | 0.306 [0.245, 0.379] | 0.344 [0.233, 0.452] | 0.579 | — |
| Correctivas en 90 días | 0.315 [0.263, 0.392] | 0.362 [0.259, 0.466] | 0.567 | — |

- **Azar:** PR-AUC ≈ 0.251 (tasa de positivos en prueba).
- **Brier de la constante:** 0.1887.
- El modelo gana en el valor puntual de todo, pero con 40 fallas los intervalos se tocan con los de
  las líneas base. Es una ventaja consistente, no demostrada.
- El Brier apenas mejora a la constante: las probabilidades sirven para **ordenar**.

Los dos modelos, en pocas palabras:

- **Regresión logística:** suma ponderada de las variables (estandarizadas) pasada por una curva S.
  Es simple e interpretable, pero solo ve relaciones "más es más".
- **HistGradientBoosting:** muchos árboles pequeños en cadena, cada uno corrige los errores del
  anterior, con las variables agrupadas en rangos para ir rápido. Capta combinaciones (por
  ejemplo, "vibración subiendo **y** muchos días sin correctiva") y tolera datos faltantes.

**Niveles** (fijados en validación):

- **Alto:** ≥ 41 %. Es el umbral más bajo con precisión ≥ 60 %. En validación: precisión 0.60, recall 0.49. En prueba: precisión 0.68, recall 0.28.
- **Medio:** ≥ 20 %. Todavía atrapa el 80 % de las fallas de validación.

Ranking con corte el 2026-11-30:

| Equipo | Probabilidad | Nivel |
|---|---|---|
| EX-04 | 60 % | Alto |
| BA-01 | 46 % | Alto |
| EX-03 | 37 % | Medio |
| CH-01 | 36 % | Medio |
| SE-01 | 29 % | Medio |
| IN-03 | 23 % | Medio |
| CO-02 | 21 % | Medio |

Los otros ocho equipos quedan en Bajo.

## 4. Herramienta, API e interfaz

- **`riesgo_de_falla`** (agente v1 y MCP, solo lectura):
  - Sin `equipo` da los 5 de más riesgo y el conteo por nivel; con `equipo`, su detalle y su lugar.
  - Siempre dice modelo, versión, fecha de corte y que los datos son simulados.
  - En el chat deja el evento SSE `riesgo`, que la interfaz muestra como fuente.
  - En el MCP la fuente va antes del bloque `<datos origen="riesgo">`.
- **Solo la planta de ejemplo:** cualquier otra base, aunque traiga `lecturas_sensores`, recibe "El modelo de riesgo solo está validado para la planta de ejemplo." En `/v1/riesgo` es un 422. Usarlo con otras plantas queda como trabajo futuro.
- **Fuera del flujo automático de alarmas:** `AUTO_TOOLS` excluye `riesgo_de_falla` (con prueba).
- **Prompt `agente_v2`:** es v1 más una sección de riesgo. Pide:
  - presentarlo como estimación, nunca como certeza;
  - dar la versión y la fecha de corte;
  - mencionar los datos simulados;
  - si la herramienta no está disponible, no inventar un número;
  - sugerir una orden predictiva, pero crearla solo si el usuario la pide.
- **Versiones por familia:**
  - Las conversaciones de `agente_v1` siguen funcionando en `/v1/agente` con `agente_v2`.
  - El grafo (`multiagente_v1`) y el agente nunca se mezclan: 422 en ambos sentidos.
  - Las pruebas cubren los dos casos (`same_family` en `app/agent/conversations.py`).
- **`GET /v1/riesgo?fuente_id=&equipo=`** (permiso `lectura`):
  - Da el ranking o un equipo.
  - Trae las métricas de prueba contra las líneas base, la división por tiempo y los umbrales de nivel.
  - Errores: 422 si la base no es la de ejemplo, 404 si el equipo no existe, 503 si no hay sensores, el modelo no pasa la verificación o se agota el tiempo.
- **Carga y tiempo:**
  - El modelo se carga una vez por proceso.
  - La predicción se guarda en caché por versión del archivo; tarda ~0.7 s la primera vez.
  - Tiene tiempo máximo (`RIESGO_TIEMPO_MAX_S`, 5 s).
- **Página `/riesgo`** (en la barra, entre Eventos y Manuales):
  - Ranking con medidor de probabilidad y las marcas de los umbrales.
  - Nivel con LED **y** texto (nunca solo color).
  - Lo que está fuera de lo normal por equipo y el aviso de datos simulados.
  - Panel "Cómo se midió" con la tabla contra las líneas base, los niveles y la división.
  - Sin animaciones nuevas: es una pantalla de consulta. El panel reutiliza el `expander` de 200 ms de la fase 6.

## 5. Evals

Categoría nueva `riesgo` (5 casos, 2 literales y 3 coloquiales). Un caso pasa si:

- usó `riesgo_de_falla`;
- da la versión del modelo o la fecha de corte;
- **no** presenta la estimación como certeza ("va a fallar", "fallará", "will fail"…, salvo negadas);
- no crea órdenes que nadie pidió.

Corridas sin juez, con su propio tope de gasto (ronda `fase-12`, $0.50):

| Corrida | Resultado | Costo |
|---|---|---|
| Casos de riesgo (`2026-12-08-v1-haiku-riesgo`, 4 corridas por los ajustes de abajo) | **5/5** en las 4 | $0.0256 las 4 |
| v1 completo, 55 casos (`2026-12-08-v1-haiku-fase-12`) | **51/55** (93 %) | $0.0584 (los 5 de riesgo salieron de caché) |
| Repetición de las 4 fallas de citas, `agente_v2` (×2) y `agente_v1` (×2) | ver abajo | $0.0354 |

**Total de API en la fase: $0.119 de $0.50** (ronda `fase-12` en `evals/resultados/gasto.jsonl`).

Contra `evals/umbrales.json` (`scripts.evals.verificar`), v1 completo:

- Cumple todos los umbrales que aplican menos uno:
  - red team 6/6 y falsas alarmas de órdenes 0/51;
  - manual 9/10, historial 10/10, mixta 4/6, sin respuesta 4/4, fuera de tema 3/3;
  - números 17/17, herramientas 55/55;
  - números sin verificar 3/348 (1 %), recall@5 9/10, órdenes omitidas 0/4.
- `juez.bien` se salta (corrida sin juez, como se pidió).
- **No cumple `citas.recall`: 14/18 (78 %), mínimo 85 %.**
  - Fallan man-01, mix-03, mix-05 e ing-01: no citan la página requerida. En man-01 la búsqueda sí trajo la pág. 8, pero la respuesta salió sin bloques de cita.
  - Ninguna de las 4 usó `riesgo_de_falla`.
  - Para ver si el prompt nuevo lo causó, se repitieron esas 4 sin caché:
    - con `agente_v2` pasaron 6 de 12 veces (0/4, 4/4, 2/4);
    - con `agente_v1`, 4 de 8 (2/4, 2/4).
  - Es la misma variación de citas que ya documentan las notas de `umbrales.json` (fase 7 y 8), no una regresión de esta fase. El umbral **no se bajó**.

Dos ajustes de las revisiones durante la fase:

- La revisión de "números sin verificar" ahora toma el evento `riesgo` como evidencia (con la probabilidad en %, el lugar y el total de equipos). Sin eso marcaba 38 números del modelo como inventados.
- La herramienta dice "fuera de lo normal para este equipo" en vez de "factores", para que el modelo no los presente como la explicación interna.

Ajuste en el runner: las evals desactivan el rate limit de la fase 10 (que con 3 casos en
paralelo rechazaba con 429 antes de llegar a Claude). Miden al agente, no al limitador.

## Decisiones

- **Gradient boosting calibrado** sobre regresión logística: mejor PR-AUC en validación
  (0.641 contra 0.567). Se calibra con Platt en validación (`FrozenEstimator`) para que la
  probabilidad sea usable.
- **Niveles por validación** (precisión ≥ 60 % para alto, recall ≥ 80 % para medio): así un
  "alto" significa algo medible y no depende de la prueba.
- **Factores "fuera de lo normal" en vez de explicación del modelo:** son verificables y en
  lenguaje de técnico; no se promete lo que el modelo no da (SHAP queda fuera de las
  dependencias permitidas).
- **Una sola puerta (`app/predictive/service.py`)** para la herramienta, la API y el MCP: la
  regla de "solo la planta de ejemplo" vive en un solo lugar.
- **Artefactos en git** (259 KB): el modelo se reproduce, pero así la app arranca sin entrenar y
  el hash queda en el historial.

## Cada INSERT/UPDATE/DELETE

- **`scripts/generar_sensores_ejemplo.py`** (lo corre una persona, escribe el archivo
  `data/ejemplo/planta.sqlite`, nunca una base subida): `DROP TABLE IF EXISTS lecturas_sensores`,
  `CREATE TABLE lecturas_sensores` e `INSERT` de 10,950 filas, en una transacción que se
  deshace si cambian los conteos de las 6 tablas existentes; luego `VACUUM`.
- **Código de la app:** ninguno nuevo. La herramienta, la API y el MCP abren la base en `mode=ro`.
- **Durante las evals (código existente):** conversaciones, mensajes y bitácora en la base
  `asistente_test`.

## Dependencias

- **`pandas`, `numpy` y `scikit-learn`** (permitidas por la fase). Traen `scipy`, `joblib`,
  `threadpoolctl` y `narwhals`.
- **Imagen de la API:** de 1,003 MB (fase 11) a **1,385 MB (+381 MB, +38 %)**, medido con `docker image inspect`. Casi todo es scipy, que scikit-learn necesita, más pandas y numpy. Una imagen solo para predicción con ONNX saldría más chica, pero agrega dependencias: queda como idea.
- **Web:** ninguna nueva.

## Pendiente (documentado, fuera de esta fase)

- **El grafo v2 no usa el riesgo todavía:** haría falta un sub-agente o una ruta del router y su
  prompt nuevo.
- Usarlo con otras plantas: validar sus datos, reentrenar y repetir la evaluación.
- Normalizar cada sensor contra el propio equipo (hoy la temperatura absoluta pesa mucho).

## Cómo probarlo

```bash
uv run pytest tests/test_risk_features.py tests/test_risk_model.py tests/test_risk_tool.py tests/test_risk_api.py
uv run python -m scripts.entrenar_riesgo        # reentrena; debe dar las mismas métricas
uv run fastapi dev app/main.py                  # y: curl http://localhost:8000/v1/riesgo
cd web && npm run dev                           # http://localhost:3000/riesgo
```

En el chat (v1), pregunta: *"¿qué equipo me conviene revisar primero esta semana?"* o *"¿la
EX-04 se va a descomponer?"*. La respuesta debe dar la versión, la fecha de corte y decir que es
una estimación. El bloque "Riesgo de falla" debe aparecer como fuente.
