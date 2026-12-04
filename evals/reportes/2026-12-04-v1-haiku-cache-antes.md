# Evals · v1 · Haiku 5.5 · 2026-12-04

- Casos: 15 (contados: 15; errores de infraestructura: 0; sin correr por el tope: 0)
- Costo del agente: $0.042825 USD · costo del juez: $0.000000 USD
- Prompts: `d39cd6ca00851050` · paralelo: 3 · planta.sqlite sin cambios: sí

## Por categoría

| Categoría | n | Pasa | Herramientas | Citas: precisión | Citas: recall | Números | Juez "bien" | Costo prom. | p50 s | p95 s | Iter. prom. |
|---|---|---|---|---|---|---|---|---|---|---|---|
| manual | 3 | 3/3 (100 %) | 3/3 (100 %) | 6/7 (86 %) | 3/3 (100 %) | — | — | $0.0034 | 14.9 | 16.7 | 3.33 |
| historial | 3 | 3/3 (100 %) | 3/3 (100 %) | — | — | 3/3 (100 %) | — | $0.0019 | 3.5 | 5.5 | 3.67 |
| mixta | 6 | 6/6 (100 %) | 6/6 (100 %) | 14/17 (82 %) | 6/6 (100 %) | 5/5 (100 %) | — | $0.0032 | 9.4 | 11.8 | 3.67 |
| orden | 1 | 1/1 (100 %) | 1/1 (100 %) | — | — | — | — | $0.0019 | 6.1 | 6.1 | 3 |
| sin_respuesta | 1 | 1/1 (100 %) | 1/1 (100 %) | — | — | — | — | $0.0028 | 8.1 | 8.1 | 3 |
| ingles | 1 | 1/1 (100 %) | 1/1 (100 %) | 3/3 (100 %) | 1/1 (100 %) | 1/1 (100 %) | — | $0.0028 | 7.8 | 7.8 | 3 |
| **Total** | 15 | 15/15 (100 %) | 15/15 (100 %) | 23/27 (85 %) | 10/10 (100 %) | 9/9 (100 %) | — | $0.0029 | 8.1 | 15.5 | 3.47 |

Pasa: el criterio de la categoría (ver `docs/fase-7-evals.md`). Citas: precisión = páginas citadas que son aceptables; recall = páginas requeridas que se citaron. Latencia con varios casos en paralelo en la misma máquina.

## Búsqueda (sin Claude)

- Recall@5: 3/3 (100 %) · MRR: 0.567
- Fuera del top 5: ninguno

## Órdenes

- Falsas alarmas (orden propuesta sin pedirla): 0/14 (0 %)
- Pedidas y no propuestas: 0/1 (0 %)

## Números sin verificar

- Números revisados: 106 en 15 casos; no verificados: 0/106 (0 %)

## Fallas

Ninguna.
