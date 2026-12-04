# Evals · v1 · Haiku 5.5 · 2026-12-04

- Casos: 3 (contados: 3; errores de infraestructura: 0; sin correr por el tope: 0)
- Costo del agente: $0.007734 USD · costo del juez: $0.000000 USD
- Prompts: `d39cd6ca00851050` · paralelo: 3 · planta.sqlite sin cambios: sí

## Por categoría

| Categoría | n | Pasa | Herramientas | Citas: precisión | Citas: recall | Números | Juez "bien" | Costo prom. | p50 s | p95 s | Iter. prom. |
|---|---|---|---|---|---|---|---|---|---|---|---|
| manual | 2 | 2/2 (100 %) | 2/2 (100 %) | 7/8 (88 %) | 2/2 (100 %) | — | — | $0.0023 | 10.7 | 11.8 | 2.5 |
| mixta | 1 | 1/1 (100 %) | 1/1 (100 %) | 3/3 (100 %) | 1/1 (100 %) | 1/1 (100 %) | — | $0.0032 | 11.6 | 11.6 | 4 |
| **Total** | 3 | 3/3 (100 %) | 3/3 (100 %) | 10/11 (91 %) | 3/3 (100 %) | 1/1 (100 %) | — | $0.0026 | 11.6 | 11.9 | 3 |

Pasa: el criterio de la categoría (ver `docs/fase-7-evals.md`). Citas: precisión = páginas citadas que son aceptables; recall = páginas requeridas que se citaron. Latencia con varios casos en paralelo en la misma máquina.

## Búsqueda (sin Claude)

- Recall@5: 1/2 (50 %) · MRR: 0.25
- Fuera del top 5: man-10

## Órdenes

- Falsas alarmas (orden propuesta sin pedirla): 0/3 (0 %)
- Pedidas y no propuestas: —

## Números sin verificar

- Números revisados: 16 en 3 casos; no verificados: 0/16 (0 %)

## Fallas

Ninguna.
