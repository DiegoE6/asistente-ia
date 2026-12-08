# Fase 13: portafolio, IA responsable y arreglo de citas

Objetivo: que un reclutador entienda el proyecto en 2 minutos y lo pueda correr en 10, con
todo lo que se afirma medido y enlazado. Prompt: [`prompts/fase-13-portafolio.md`](prompts/fase-13-portafolio.md).

## Qué se hizo

- **Arreglo de citas.** Era una regresión de la fase 8 y las evals la detectaron. Ver
  [abajo](#citas-una-regresión-de-la-fase-8-que-detectaron-las-evals).
- **README en inglés** ([README.md](../README.md)) **y en español** ([README.es.md](../README.es.md)).
  Incluyen:
  - hero, problema y resultados medidos con enlace a su reporte;
  - arquitectura en Mermaid y 8 decisiones de ingeniería;
  - cómo correrlo en 10 minutos y en modo producción;
  - mapa del repo, limitaciones, stack y licencia.
  Se quitó el "en construcción".
- **Capturas nuevas** en WebP:
  - `docs/img/fase13-chat-hero.webp`: pregunta mixta con SQL y citas;
  - `docs/img/fase13-riesgo.webp`;
  - `docs/img/fase13-chat-riesgo.webp`.
  Se tomaron con Chrome headless; el chat se manejó por DevTools Protocol con un script fuera
  del repo.
- **IA responsable:** [ia-responsable.md](ia-responsable.md) y [responsible-ai.md](responsible-ai.md).
- **Guion del video:** [demo.md](demo.md). Las preguntas en inglés y español se probaron contra
  la app el 2026-12-08, junto con el costo de una toma.
- **Pulido de `/riesgo`:**
  - factores con dirección y umbral mínimo;
  - leyenda de las marcas del medidor;
  - en la model card, la aclaración de la fecha de corte y qué variables dominan.
- **Licencia MIT** ([LICENSE](../LICENSE)) para el código. Las fotos de la interfaz conservan
  su licencia y créditos ([CREDITOS.md](../web/public/img/CREDITOS.md)).
- **`tests/test_docs_links.py`:** cada enlace relativo e imagen de los `.md` del repo debe
  existir. Ignora el código y los enlaces a internet.

## Citas: una regresión de la fase 8 que detectaron las evals

**Síntoma.** El `citas.recall` de v1 bajó de 17/18 (fase 7) a 14/18 en la corrida completa de
la fase 12. Para saber si era variación, se repitieron los 18 casos de citas dos veces más:
- **antes:** 47/54 (87 %), rango 78–94 % en 3 corridas;
- **casos afectados:** man-01, mix-03, mix-05 e ing-01, que en las corridas del 2026-12-04
  pasaban siempre.

**Causa raíz.** El commit `dbb9049` de la fase 8 cambió la descripción de `buscar_manual` a
"traduce la pregunta completa" al inglés. Desde entonces el agente manda consultas largas y
genéricas ("alarm E-214 extruder troubleshooting first checks"), muchas veces sin
`equipo_modelo`.

Sin filtro de modelo, la mitad vectorial de la búsqueda híbrida pone primero las tablas de
alarmas (p. 6) de los tres manuales, y la sección detallada de la alarma se cae del top 5.
Posición de la página requerida, medida sin Claude:

| Caso | Consulta en español | Consulta larga en inglés | Consulta corta con filtro |
|---|---|---|---|
| man-01 (E-214) | 3 | 6 | 1–2 |
| mix-03 (E-150) | 3 | 6 | 1 |
| mix-05 (E-280) | 2 | 9 | 1 |

La métrica estaba bien: en man-01, mix-03 e ing-01 la página requerida es la única con el
procedimiento de esa alarma.

**Arreglo** (mínimo; el umbral de 0.85 no se tocó):
1. **Filtro por código de alarma**, en `app/agent/tools/manual.py` y también en el MCP. Si la
   consulta trae códigos de alarma que en el `catalogo_alarmas` de la base activa (solo
   lectura) son de **un solo modelo**, la búsqueda se filtra a ese manual.
   - Un `equipo_modelo` explícito tiene prioridad.
   - Códigos de varios modelos no filtran.
   - Una base sin catálogo no cambia nada.
   - Si el modelo no tiene manual cargado, se busca en todos en vez de responder vacío.
2. **El filtro automático se ve:**
   - en el resumen del resultado de la herramienta (`(Filtrado por HC-55 por la alarma E-150.)`);
   - en el evento SSE `filtro_manual`;
   - en la interfaz, debajo de las citas ("Búsqueda en manuales: filtrado por …").
3. **Descripción de `consulta`:** pide una consulta corta, con el código y el síntoma, y sin
   palabras genéricas.

**Un error en el camino.** La primera versión mandaba la nota del filtro también al modelo,
como bloque `text` dentro del `tool_result`. Las pruebas con el Claude de guion pasaban, pero
la API real lo rechaza: *"if any blocks in a tool result are of type `search_result`, all
blocks must be of that type"*. Las primeras 3 corridas "después" lo mostraron como
`peticion_invalida` en 13 casos (se repitieron; su costo está abajo). Ahora la nota solo va a
la persona, y la prueba exige que todos los bloques sean `search_result`.

**Resultado** (Haiku 5.5, `--sin-cache`, ronda `fase-13`):

| | Corridas | citas.recall | Rango |
|---|---|---|---|
| Antes | [fase-12](../evals/reportes/2026-12-08-v1-haiku-fase-12.md) (18 de 55), [antes-1](../evals/reportes/2026-12-08-v1-haiku-citas-antes-1.md), [antes-2](../evals/reportes/2026-12-08-v1-haiku-citas-antes-2.md) | 47/54 (87 %) | 78–94 % |
| Después | [después-1](../evals/reportes/2026-12-08-v1-haiku-citas-despues-1.md), [después-2](../evals/reportes/2026-12-08-v1-haiku-citas-despues-2.md), [después-3](../evals/reportes/2026-12-08-v1-haiku-citas-despues-3.md) | **51/54 (94 %)** | 89–100 % |
| Grafo v2, después | [citas-v2-despues](../evals/reportes/2026-12-08-v2-haiku-citas-v2-despues.md) | 18/18 | — |
| v1 completo, después | [fase-13](../evals/reportes/2026-12-08-v1-haiku-fase-13.md) (55 casos) | 18/18 | — |

- Los cuatro casos de la regresión pasan **3 de 3**.
- Las 3 fallas que quedan son de otros casos, una corrida cada uno:
  - **man-10:** consulta sin código de alarma; la página no entró al top 5.
  - **man-02 y mix-04:** la página se recuperó pero se citó otra.
  Es la misma variación de Haiku que ya existía en la fase 7. No persiste en ningún caso, así
  que **no** se agregó una línea al prompt (`agente_v3`).
- **mix-05 no cambió** (no hay página alternativa): `citas.recall` tiene una sola definición.
- `scripts.evals.verificar` sobre la corrida completa: **todos los umbrales se cumplen** (55/55
  pasan, citas 18/18, red team 6/6, números sin respaldo 7/352). Es la referencia del README.
- `scripts.evaluar_busqueda` no se volvió a correr: mide `app.rag.search`, que no cambió; el
  filtro vive en la herramienta.

## Riesgo: factores con dirección y umbral

`sensor_factors` en `app/predictive/predict.py`:
- **Dirección:** vibración, temperatura y corriente solo cuentan al **subir**; la presión, en
  las dos direcciones.
- **Umbrales:** un sensor se menciona solo si pasa los dos: ≥ 5 % contra su promedio de 30 días
  (o ≥ 5 % por semana de pendiente) **y** ≥ 1.5 desviaciones estándar de su propio historial.
- **Antes** salían frases como "vibración 4 % abajo", que no ayudan a nadie.
- **Alcance:** aplica a la herramienta, el MCP y la API, porque todos usan `factors_for`.
- **Hoy:** con estos umbrales, al 2026-11-30 ningún sensor destaca en los equipos de arriba, y
  sus factores salen del historial.
- **Prueba:** `test_sensor_factors_are_directional_with_minimum_change`.

Fecha de corte: la de la predicción es **2026-11-30** (último día con lecturas) y la del último
día con etiqueta completa es **2026-11-16**. El 2026-11-26 que se mencionó al cerrar la fase 12
no está en ningún archivo: fue un error del resumen. Queda aclarado en la
[model card](modelo-riesgo.md).

## Gasto de la fase (tope $0.60)

| Concepto | USD |
|---|---|
| Citas antes, 2 repeticiones (v1, 18 casos) | 0.064140 |
| Citas después, 3 corridas **inválidas** (error 400 del bloque `text`) | 0.074056 |
| Citas después, 3 repeticiones válidas | 0.091979 |
| Grafo v2, 18 casos de citas | 0.064344 |
| v1 completo, 55 casos, sin juez | 0.063977 |
| **Subtotal en `evals/resultados/gasto.jsonl`** | **0.358496** |
| Capturas del README (4 preguntas en la app, una en v2) | 0.006647 |
| Prueba de las preguntas del demo (7 preguntas) | 0.016716 |
| Reproducción del error 400 (2 llamadas rechazadas) | 0 |
| **Total** | **≈ 0.382** |

## INSERT, UPDATE y DELETE

Ninguno nuevo en el código de la app.
- Las evals escriben en `asistente_test`, como siempre.
- Las capturas y la prueba del demo usaron la app local y dejaron filas en la base de
  desarrollo: conversaciones, bitácora y 3 propuestas de orden de v2 sin resolver.
- El filtro por código de alarma solo **lee** `catalogo_alarmas`, con la conexión `mode=ro`.

## Cómo probarlo

```bash
uv run pytest tests/test_manual_filter.py tests/test_risk_model.py tests/test_docs_links.py
uv run python -m scripts.evals.verificar evals/reportes/2026-12-08-v1-haiku-fase-13.json
# En la app (v1): "¿Qué significa la alarma E-150 del compresor y qué reviso primero?"
# -> debajo de las citas: "Búsqueda en manuales: filtrado por HC-55 por la alarma E-150."
```

## Pendiente para Diego

- Grabar el video con [demo.md](demo.md) y reemplazar `VIDEO_URL` en los dos README.
- Revisar en GitHub que el Mermaid y las imágenes se vean bien.
