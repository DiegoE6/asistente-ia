# Métricas de `riesgo_v1` (generado por scripts.entrenar_riesgo)

Datos **simulados** de la planta de ejemplo, 2024-12-01 a 2026-11-30. Etiqueta: correctiva entre t+1 y t+14. Modelo elegido: `gradient_boosting`.

## División por tiempo

| Conjunto | Desde | Hasta | Filas | Positivos | Tasa | Fallas (eventos) |
|---|---|---|---|---|---|---|
| entrenamiento | 2024-12-30 | 2026-03-31 | 6636 | 1840 | 0.277 | 169 |
| validacion | 2026-04-15 | 2026-07-31 | 1571 | 449 | 0.286 | 46 |
| prueba | 2026-08-15 | 2026-11-16 | 1362 | 342 | 0.251 | 40 |

## Prueba (IC 95 % por bootstrap de semanas)

| Método | PR-AUC | Precision@3 | ROC-AUC | Precisión | Recall | Brier |
|---|---|---|---|---|---|---|
| gradient_boosting (calibrado, elegido) | 0.432 [0.363, 0.501] | 0.426 [0.337, 0.512] | 0.621 | 0.344 | 0.503 | 0.1802 |
| regresion_logistica (sin calibrar) | 0.386 [0.34, 0.439] | 0.379 [0.337, 0.439] | 0.585 | 0.284 | 0.567 | 0.2402 |
| línea base: regla_vibracion | 0.293 [0.24, 0.377] | 0.291 [0.201, 0.394] | 0.499 | 0.247 | 0.728 | — |
| línea base: dias_desde_correctiva | 0.306 [0.245, 0.379] | 0.344 [0.233, 0.452] | 0.579 | 0.252 | 0.883 | — |
| línea base: correctivas_90d | 0.315 [0.263, 0.392] | 0.362 [0.259, 0.466] | 0.567 | 0.251 | 0.886 | — |

Precisión y recall: cada método con el umbral que en validación atrapa el 80 % de las fallas. Brier de referencia (decir siempre la tasa de fallas de entrenamiento): 0.1887.

## Niveles (umbrales elegidos en validación)

| Nivel | Probabilidad | Precisión (validación) | Recall (validación) |
|---|---|---|---|
| alto | ≥ 0.4112 | 0.601 | 0.492 |
| medio | ≥ 0.2036 | 0.405 | 0.802 |
| bajo | < 0.2036 | — | — |

En prueba, el nivel alto: precisión 0.679, recall 0.278.

## Importancia por permutación (prueba, caída del PR-AUC)

| Variable | Media | Desv. |
|---|---|---|
| temperatura_c_media7 | 0.0693 | 0.0061 |
| temperatura_c_media30 | 0.0534 | 0.0072 |
| dias_desde_correctiva | 0.0435 | 0.0065 |
| presion_bar_pend7 | 0.0287 | 0.0022 |
| temperatura_c_pend7 | 0.0284 | 0.0032 |
| vibracion_mm_s_media7 | 0.0246 | 0.0032 |
| presion_bar_media30 | 0.0245 | 0.0079 |
| presion_bar_z | 0.0222 | 0.0023 |
| dias_desde_preventiva | 0.0152 | 0.0051 |
| edad_anios | 0.014 | 0.002 |
| vibracion_mm_s_desv7 | 0.0138 | 0.0039 |
| correctivas_90d | 0.0131 | 0.004 |
