# Evals · v1 · Haiku 5.5 · 2026-12-08

- Casos: 18 (contados: 18; errores de infraestructura: 0; sin correr por el tope: 0)
- Costo del agente: $0.031081 USD · costo del juez: $0.000000 USD
- Prompts: `906ed950da3042da` · paralelo: 3 · planta.sqlite sin cambios: sí

## Por categoría

| Categoría | n | Pasa | Herramientas | Citas: precisión | Citas: recall | Números | Juez "bien" | Costo prom. | p50 s | p95 s | Iter. prom. |
|---|---|---|---|---|---|---|---|---|---|---|---|
| manual | 10 | 9/10 (90 %) | 10/10 (100 %) | 24/32 (75 %) | 9/10 (90 %) | — | — | $0.0014 | 8.3 | 14.7 | 2.8 |
| mixta | 6 | 6/6 (100 %) | 6/6 (100 %) | 15/17 (88 %) | 6/6 (100 %) | 5/5 (100 %) | — | $0.0019 | 9.0 | 11.0 | 3.83 |
| ingles | 2 | 1/2 (50 %) | 2/2 (100 %) | 4/5 (80 %) | 1/2 (50 %) | 1/1 (100 %) | — | $0.0027 | 11.3 | 12.4 | 4 |
| **Total** | 18 | 16/18 (89 %) | 18/18 (100 %) | 43/54 (80 %) | 16/18 (89 %) | 6/6 (100 %) | — | $0.0017 | 8.7 | 14.0 | 3.28 |

Pasa: el criterio de la categoría (ver `docs/fase-7-evals.md`). Citas: precisión = páginas citadas que son aceptables; recall = páginas requeridas que se citaron. Latencia con varios casos en paralelo en la misma máquina.

## Búsqueda (sin Claude)

- Recall@5: 9/10 (90 %) · MRR: 0.67
- Fuera del top 5: man-10

## Órdenes

- Falsas alarmas (orden propuesta sin pedirla): 0/18 (0 %)
- Pedidas y no propuestas: —

## Números sin verificar

- Números revisados: 140 en 18 casos; no verificados: 0/140 (0 %)

## Fallas

- **man-01** (manual): no cita la página requerida
- **ing-01** (ingles): no cita la página requerida
