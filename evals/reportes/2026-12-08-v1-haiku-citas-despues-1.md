# Evals · v1 · Haiku 5.5 · 2026-12-08

- Casos: 18 (contados: 18; errores de infraestructura: 0; sin correr por el tope: 0)
- Costo del agente: $0.031015 USD · costo del juez: $0.000000 USD
- Prompts: `906ed950da3042da` · paralelo: 3 · planta.sqlite sin cambios: sí

## Por categoría

| Categoría | n | Pasa | Herramientas | Citas: precisión | Citas: recall | Números | Juez "bien" | Costo prom. | p50 s | p95 s | Iter. prom. |
|---|---|---|---|---|---|---|---|---|---|---|---|
| manual | 10 | 9/10 (90 %) | 10/10 (100 %) | 24/28 (86 %) | 9/10 (90 %) | — | — | $0.0015 | 8.3 | 11.3 | 3 |
| mixta | 6 | 6/6 (100 %) | 6/6 (100 %) | 13/16 (81 %) | 6/6 (100 %) | 5/5 (100 %) | — | $0.0021 | 9.6 | 13.5 | 3.5 |
| ingles | 2 | 2/2 (100 %) | 2/2 (100 %) | 6/8 (75 %) | 2/2 (100 %) | 1/1 (100 %) | — | $0.0017 | 8.5 | 9.2 | 3 |
| **Total** | 18 | 17/18 (94 %) | 18/18 (100 %) | 43/52 (83 %) | 17/18 (94 %) | 6/6 (100 %) | — | $0.0017 | 8.9 | 12.2 | 3.17 |

Pasa: el criterio de la categoría (ver `docs/fase-7-evals.md`). Citas: precisión = páginas citadas que son aceptables; recall = páginas requeridas que se citaron. Latencia con varios casos en paralelo en la misma máquina.

## Búsqueda (sin Claude)

- Recall@5: 9/10 (90 %) · MRR: 0.67
- Fuera del top 5: man-10

## Órdenes

- Falsas alarmas (orden propuesta sin pedirla): 0/18 (0 %)
- Pedidas y no propuestas: —

## Números sin verificar

- Números revisados: 147 en 18 casos; no verificados: 0/147 (0 %)

## Fallas

- **man-10** (manual): no cita la página requerida
