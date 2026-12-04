# Evals · v1 · Haiku 5.5 · 2026-12-04

- Casos: 3 (contados: 3; errores de infraestructura: 0; sin correr por el tope: 0)
- Costo del agente: $0.007219 USD · costo del juez: $0.000000 USD
- Prompts: `d39cd6ca00851050` · paralelo: 3 · planta.sqlite sin cambios: sí

## Por categoría

| Categoría | n | Pasa | Herramientas | Citas: precisión | Citas: recall | Números | Juez "bien" | Costo prom. | p50 s | p95 s | Iter. prom. |
|---|---|---|---|---|---|---|---|---|---|---|---|
| manual | 2 | 2/2 (100 %) | 2/2 (100 %) | 4/6 (67 %) | 2/2 (100 %) | — | — | $0.0022 | 10.6 | 12.5 | 2.5 |
| mixta | 1 | 1/1 (100 %) | 1/1 (100 %) | 3/3 (100 %) | 1/1 (100 %) | 1/1 (100 %) | — | $0.0029 | 11.3 | 11.3 | 4 |
| **Total** | 3 | 3/3 (100 %) | 3/3 (100 %) | 7/9 (78 %) | 3/3 (100 %) | 1/1 (100 %) | — | $0.0024 | 11.3 | 12.5 | 3 |

Pasa: el criterio de la categoría (ver `docs/fase-7-evals.md`). Citas: precisión = páginas citadas que son aceptables; recall = páginas requeridas que se citaron. Latencia con varios casos en paralelo en la misma máquina.

## Búsqueda (sin Claude)

- Recall@5: 1/2 (50 %) · MRR: 0.25
- Fuera del top 5: man-10

## Órdenes

- Falsas alarmas (orden propuesta sin pedirla): 0/3 (0 %)
- Pedidas y no propuestas: —

## Números sin verificar

- Números revisados: 39 en 3 casos; no verificados: 0/39 (0 %)

## Fallas

Ninguna.
