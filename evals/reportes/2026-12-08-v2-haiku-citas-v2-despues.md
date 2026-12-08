# Evals · v2 · Haiku 5.5 · 2026-12-08

- Casos: 18 (contados: 18; errores de infraestructura: 0; sin correr por el tope: 0)
- Costo del agente: $0.064344 USD · costo del juez: $0.000000 USD
- Prompts: `906ed950da3042da` · paralelo: 3 · planta.sqlite sin cambios: sí

## Por categoría

| Categoría | n | Pasa | Herramientas | Citas: precisión | Citas: recall | Números | Juez "bien" | Costo prom. | p50 s | p95 s | Iter. prom. |
|---|---|---|---|---|---|---|---|---|---|---|---|
| manual | 10 | 10/10 (100 %) | 10/10 (100 %) | 23/29 (79 %) | 10/10 (100 %) | — | — | $0.0036 | 20.3 | 31.2 | 5.7 |
| mixta | 6 | 6/6 (100 %) | 6/6 (100 %) | 16/20 (80 %) | 6/6 (100 %) | 5/5 (100 %) | — | $0.0038 | 17.5 | 23.4 | 8.17 |
| ingles | 2 | 2/2 (100 %) | 2/2 (100 %) | 6/8 (75 %) | 2/2 (100 %) | 1/1 (100 %) | — | $0.0027 | 14.5 | 14.6 | 6 |
| **Total** | 18 | 18/18 (100 %) | 18/18 (100 %) | 45/57 (79 %) | 18/18 (100 %) | 6/6 (100 %) | — | $0.0036 | 17.2 | 29.1 | 6.56 |

Pasa: el criterio de la categoría (ver `docs/fase-7-evals.md`). Citas: precisión = páginas citadas que son aceptables; recall = páginas requeridas que se citaron. Latencia con varios casos en paralelo en la misma máquina.

## Búsqueda (sin Claude)

- Recall@5: 9/10 (90 %) · MRR: 0.67
- Fuera del top 5: man-10

## Órdenes

- Falsas alarmas (orden propuesta sin pedirla): 0/18 (0 %)
- Pedidas y no propuestas: —

## Números sin verificar

- Números revisados: 143 en 18 casos; no verificados: 3/143 (2 %)
  - man-06: 8.7
  - man-07: 250
  - ing-01: 90

## Fallas

Ninguna.
