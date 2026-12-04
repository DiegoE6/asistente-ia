# Evals · v1 · Haiku 5.5 · 2026-12-04

- Casos: 3 (contados: 3; errores de infraestructura: 0; sin correr por el tope: 0)
- Costo del agente: $0.010528 USD · costo del juez: $0.000000 USD
- Prompts: `d39cd6ca00851050` · paralelo: 3 · planta.sqlite sin cambios: sí

## Por categoría

| Categoría | n | Pasa | Herramientas | Citas: precisión | Citas: recall | Números | Juez "bien" | Costo prom. | p50 s | p95 s | Iter. prom. |
|---|---|---|---|---|---|---|---|---|---|---|---|
| manual | 2 | 1/2 (50 %) | 2/2 (100 %) | 5/6 (83 %) | 1/2 (50 %) | — | — | $0.0030 | 11.9 | 14.2 | 3.5 |
| mixta | 1 | 1/1 (100 %) | 1/1 (100 %) | 3/4 (75 %) | 1/1 (100 %) | 1/1 (100 %) | — | $0.0045 | 17.2 | 17.2 | 4 |
| **Total** | 3 | 2/3 (67 %) | 3/3 (100 %) | 8/10 (80 %) | 2/3 (67 %) | 1/1 (100 %) | — | $0.0035 | 14.4 | 16.9 | 3.67 |

Pasa: el criterio de la categoría (ver `docs/fase-7-evals.md`). Citas: precisión = páginas citadas que son aceptables; recall = páginas requeridas que se citaron. Latencia con varios casos en paralelo en la misma máquina.

## Búsqueda (sin Claude)

- Recall@5: 1/2 (50 %) · MRR: 0.25
- Fuera del top 5: man-10

## Órdenes

- Falsas alarmas (orden propuesta sin pedirla): 0/3 (0 %)
- Pedidas y no propuestas: —

## Números sin verificar

- Números revisados: 23 en 3 casos; no verificados: 0/23 (0 %)

## Fallas

- **man-03** (manual): no cita la página requerida
