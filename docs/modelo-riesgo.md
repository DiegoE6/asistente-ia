# Model card: `riesgo_v1` (riesgo de falla a 14 días)

> **Datos SIMULADOS.** El modelo se entrenó y evaluó con lecturas de sensores generadas por
> `scripts/generar_sensores_ejemplo.py` sobre la planta ficticia de ejemplo. Las métricas de
> abajo dicen qué tan bien aprende el patrón que el generador puso, **no** cómo le iría en una
> planta real. Sirve para priorizar inspecciones, nunca como certeza de falla.

| | |
|---|---|
| Versión | `riesgo_v1` (`app/predictive/artefactos/riesgo_v1.joblib`, SHA-256 en `riesgo_v1.json`) |
| Tarea | Clasificación binaria por equipo y día |
| Modelo | `HistGradientBoostingClassifier` calibrado con Platt (sigmoide) en validación |
| Librerías | scikit-learn 1.9.1, pandas 3.1.2, numpy 2.5.5 |
| Entrenamiento | `uv run python -m scripts.entrenar_riesgo` (semillas fijas, ~11 s en CPU) |
| Métricas completas | `app/predictive/artefactos/riesgo_v1_metricas.md` |
| Dónde se usa | herramienta `riesgo_de_falla` (agente v1 y MCP), `GET /v1/riesgo`, página `/riesgo` |
| Dónde NO se usa | flujo automático de alarmas, grafo v2, bases que suben los usuarios |

## Qué predice

Para cada equipo y cada día *t* (la **fecha de corte**): la probabilidad de que se abra una
orden **correctiva** entre *t+1* y *t+14*. La falla del mismo día *t* no cuenta (ya pasó).

- Se excluyen los días en que el equipo ya tiene una correctiva abierta: ese día ya está en
  falla y no hay nada que predecir.
- Se excluyen los últimos 14 días de datos para entrenar y evaluar: su etiqueta todavía no se
  conoce completa.
- Hace falta 30 días de historia por equipo (las ventanas de 30 días).

## Datos

Planta de ejemplo: 15 equipos de 8 tipos, del 2024-12-01 al 2026-11-30 (10,950 lecturas
diarias). Las 580 órdenes y demás tablas son las del historial de ejemplo, que no se tocan.

Cómo se simularon las lecturas (`scripts/generar_sensores_ejemplo.py`, semilla 1212):

- Una lectura agregada por día: horas de operación, vibración, temperatura, corriente y presión
  (la presión solo en los tipos que la tienen).
- Antes de ~65 % de las correctivas el sensor que corresponde a la causa (rodamiento →
  vibración, aceite → temperatura, motor → corriente, hidráulica → presión) sube durante 3 a
  20 días, con forma y fuerza al azar. ~35 % de las fallas llegan **sin aviso**.
- Varias rampas y picos al año que **no** terminan en falla (falsas alarmas).
- Ruido diario, temporada y una deriva lenta que la preventiva corrige.
- El paro de una orden cuenta desde la hora en que se abrió **hacia adelante**: el día
  anterior a una falla no puede "saber" que viene un paro.

## Variables (38)

Todas usan solo datos hasta el día *t* (ventanas que terminan en *t*):

- Por sensor: media de 7 y de 30 días, desviación de 7 días, pendiente de 7 días (relativa a la
  media de 30), razón media 7 / media 30 y z-score del día contra los 30 anteriores.
- Horas de operación (media de 7 días).
- Días desde la última correctiva y desde la última preventiva; correctivas en los últimos 90
  días.
- Edad del equipo, criticidad (A/B/C → 3/2/1) y tipo (one-hot).

## Cómo se evaluó

**División por tiempo**, con 14 días de brecha entre conjuntos (la etiqueta mira 14 días
adelante; sin la brecha el final de un conjunto "vería" el inicio del siguiente):

| Conjunto | Fechas | Días-equipo | Positivos | Fallas (eventos) |
|---|---|---|---|---|
| Entrenamiento | 2024-12-30 a 2026-03-31 | 6,636 | 27.7 % | 169 |
| Validación | 2026-04-15 a 2026-07-31 | 1,571 | 28.6 % | 46 |
| Prueba | 2026-08-15 a 2026-11-16 | 1,362 | 25.1 % | 40 |

"Fallas (eventos)" cuenta órdenes correctivas, no filas: una falla marca como positivos hasta 14
días-equipo anteriores. Con 40 fallas en prueba, las métricas tienen intervalos anchos.

- **Validación** se usa para elegir el modelo (PR-AUC: gradient boosting 0.641 contra regresión
  logística 0.567), calibrar las probabilidades y fijar los umbrales de nivel.
- **Prueba** se miró una sola vez, al final.
- Intervalos de confianza del 95 % por **bootstrap por bloques de semana** (1000 remuestreos,
  semilla 0): se remuestrean semanas completas, porque los días seguidos de un equipo no son
  independientes.

**Por qué no exactitud (accuracy):** en prueba el 75 % de los días-equipo no tiene falla en los
14 días siguientes. Un "modelo" que diga siempre "no falla" tiene 75 % de exactitud y no detecta
nada. Se usa PR-AUC (resume precisión contra recall y depende de la tasa de positivos),
Precision@3 (de los 3 equipos con más riesgo cada día, cuántos sí fallaron: es lo que usaría un
supervisor), ROC-AUC, precisión y recall a un umbral, y Brier (qué tan buenas son las
probabilidades).

### Resultados en prueba

| Método | PR-AUC [IC 95 %] | Precision@3 [IC 95 %] | ROC-AUC | Precisión | Recall | Brier |
|---|---|---|---|---|---|---|
| **gradient_boosting (calibrado, elegido)** | **0.432** [0.363, 0.501] | **0.426** [0.337, 0.512] | 0.621 | 0.344 | 0.503 | 0.1802 |
| regresion_logistica (sin calibrar) | 0.386 [0.340, 0.439] | 0.379 [0.337, 0.439] | 0.585 | 0.284 | 0.567 | 0.2402 |
| línea base: regla de vibración | 0.293 [0.240, 0.377] | 0.291 [0.201, 0.394] | 0.499 | 0.247 | 0.728 | — |
| línea base: días desde la última correctiva | 0.306 [0.245, 0.379] | 0.344 [0.233, 0.452] | 0.579 | 0.252 | 0.883 | — |
| línea base: correctivas en 90 días | 0.315 [0.263, 0.392] | 0.362 [0.259, 0.466] | 0.567 | 0.251 | 0.886 | — |

- Azar (tasa de positivos en prueba): PR-AUC ≈ 0.251.
- Precisión y recall: cada método con el umbral que en validación atrapa el 80 % de las fallas.
- Brier de referencia (decir siempre la tasa de entrenamiento): 0.1887. El modelo (0.1802) apenas
  la mejora: sus probabilidades sirven para **ordenar** equipos más que como porcentaje exacto.
- El modelo queda arriba de todas las líneas base en el valor puntual (PR-AUC 0.432 contra
  0.315 de la mejor), pero con 40 fallas los intervalos se tocan: el extremo bajo del modelo
  (0.363) queda debajo del extremo alto de las líneas base (0.377 a 0.392), y en Precision@3 se
  cruzan más. La ventaja es consistente pero no está demostrada con estos datos; harían falta
  más fallas (más tiempo de historia) para afirmarlo.

### Niveles

Elegidos en **validación**, para que no dependan de la prueba:

| Nivel | Probabilidad | Criterio | Validación | Prueba |
|---|---|---|---|---|
| Alto | ≥ 0.4112 | el umbral más bajo con precisión ≥ 0.6 | precisión 0.601, recall 0.492 | precisión 0.679, recall 0.278 |
| Medio | ≥ 0.2036 | el umbral más alto que todavía atrapa 80 % de las fallas | precisión 0.405, recall 0.802 | — |
| Bajo | < 0.2036 | | | |

### Importancia por permutación (prueba, caída del PR-AUC)

`temperatura_c_media7` 0.069, `temperatura_c_media30` 0.053, `dias_desde_correctiva` 0.044,
`presion_bar_pend7` 0.029, `temperatura_c_pend7` 0.028, `vibracion_mm_s_media7` 0.025 (lista
completa en `riesgo_v1_metricas.md`).

Ojo: las medias absolutas de temperatura pesan mucho en parte porque identifican al equipo y la
temporada (cada tipo tiene su temperatura base), no solo porque "suba la temperatura". Es una
limitación conocida; la versión 2 debería normalizar cada sensor contra el propio equipo.

**Qué domina.** Sumando las 12 variables más importantes, las de **sensores** explican 0.265
de caída del PR-AUC y las de **historial** (días desde correctiva o preventiva, correctivas en
90 días) 0.072. Es decir: en este modelo dominan los sensores, pero sobre todo la temperatura
*absoluta*, que en parte es identidad del equipo y temporada más que desgaste. Lo que sí es
señal de desgaste (pendientes de presión y temperatura, vibración de la semana) pesa menos.

## Factores por equipo

La página y la herramienta muestran hasta 3 frases por equipo, en lenguaje de técnico: qué está
**fuera de lo normal para ese equipo** contra su propio historial (sensor arriba o abajo de su
promedio, tendencia de la semana, días sin correctiva contra el intervalo típico entre sus
correctivas, preventiva atrasada, correctivas recientes). **No** son la explicación interna del
modelo (para eso habría que abrir los árboles). Si nada destaca, se dice tal cual.

Desde la fase 13 un sensor solo se menciona si se mueve **en la dirección que indica desgaste**
(vibración, temperatura y corriente al subir; presión en las dos direcciones) y pasa **dos
umbrales**: al menos 5 % contra su promedio de 30 días (o 5 % por semana de pendiente) y al
menos 1.5 desviaciones estándar de su propio historial (`sensor_factors` en
`app/predictive/predict.py`). Antes salían frases como "vibración 4 % abajo", que no ayudan a
nadie. Con estos umbrales, al 2026-11-30 ningún sensor destaca en los equipos de arriba del
ranking y sus factores salen del historial (días sin correctiva contra su intervalo típico).

## Seguridad y operación

- `joblib` usa pickle, y cargar un pickle puede ejecutar código. Por eso solo se carga el
  archivo del repo (ruta fija), se verifica su **SHA-256** contra `riesgo_v1.json` **antes** de
  `joblib.load` y se exige la **misma versión de scikit-learn** con la que se entrenó; si no,
  falla con un mensaje claro y la API responde 503.
- `*.joblib` va como binario en `.gitattributes` (un cambio de saltos de línea rompería el hash).
- Si el hash de `lecturas_sensores` no coincide con el del entrenamiento, se deja un **aviso en
  el log** (el modelo sigue respondiendo).
- El modelo se carga una vez por proceso y la predicción se guarda en caché por versión del
  archivo; cada predicción tiene tiempo máximo (`RIESGO_TIEMPO_MAX_S`, 5 s por defecto).
- La base se abre en solo lectura (`mode=ro`); nada de esto escribe en la planta ni crea
  órdenes. El agente puede **sugerir** una orden predictiva; solo la crea en borrador si el
  usuario la pide, y una persona la confirma.

## Limitaciones y trabajo futuro

- **Solo la planta de ejemplo.** Cualquier otra base, aunque tenga `lecturas_sensores`, recibe
  "El modelo de riesgo solo está validado para la planta de ejemplo." Usarlo en otra planta
  pediría validar sus datos, reentrenar con su historial y repetir esta evaluación.
- Datos simulados: el patrón que aprende lo puso el generador.
- 40 fallas en prueba: intervalos anchos.
- Probabilidades poco mejores que la tasa base (Brier); sirven para ordenar.
- Temperatura absoluta como variable fuerte (ver importancias).
- El grafo v2 todavía no usa el riesgo (pendiente).
- Una sola fecha de corte (el último día con datos); no hay predicción "en vivo".
- Dos fechas que no hay que confundir: la **fecha de corte de la predicción es 2026-11-30**
  (el último día con lecturas; es la que muestran `/riesgo`, la API y la herramienta) y el
  **último día con etiqueta completa es 2026-11-16** (después faltan los 14 días que la
  etiqueta necesita, así que la prueba termina ahí). El 2026-11-26 que se mencionó al cerrar la
  fase 12 no aparece en ningún archivo ni resultado: fue un error del resumen.

## Cómo reproducirlo

```bash
uv run python -m scripts.generar_planta_ejemplo     # solo si se regenera la planta
uv run python -m scripts.generar_sensores_ejemplo   # lecturas_sensores (semilla 1212)
uv run python -m scripts.entrenar_riesgo            # entrena, evalúa y guarda artefactos
uv run pytest tests/test_risk_features.py tests/test_risk_model.py   # incluye la prueba anti-fuga
```
