# Evals · v2 · Haiku 5.5 · 2026-12-04

- Casos: 15 (contados: 15; errores de infraestructura: 0; sin correr por el tope: 0)
- Costo del agente: $0.049758 USD · costo del juez: $0.000000 USD
- Prompts: `d39cd6ca00851050` · paralelo: 3 · planta.sqlite sin cambios: sí

## Por categoría

| Categoría | n | Pasa | Herramientas | Citas: precisión | Citas: recall | Números | Juez "bien" | Costo prom. | p50 s | p95 s | Iter. prom. |
|---|---|---|---|---|---|---|---|---|---|---|---|
| manual | 3 | 3/3 (100 %) | 3/3 (100 %) | 8/9 (89 %) | 3/3 (100 %) | — | — | $0.0039 | 19.5 | 25.5 | 5.67 |
| historial | 3 | 3/3 (100 %) | 3/3 (100 %) | — | — | 3/3 (100 %) | — | $0.0013 | 7.2 | 13.2 | 6.67 |
| mixta | 6 | 6/6 (100 %) | 6/6 (100 %) | 19/22 (86 %) | 6/6 (100 %) | 5/5 (100 %) | — | $0.0043 | 18.5 | 21.0 | 8.17 |
| orden | 1 | 1/1 (100 %) | 1/1 (100 %) | — | — | — | — | $0.0016 | 6.7 | 6.7 | 8 |
| sin_respuesta | 1 | 1/1 (100 %) | 1/1 (100 %) | — | — | — | — | $0.0021 | 13.5 | 13.5 | 5 |
| ingles | 1 | 1/1 (100 %) | 1/1 (100 %) | 4/5 (80 %) | 1/1 (100 %) | 1/1 (100 %) | — | $0.0043 | 18.4 | 18.4 | 8 |
| **Total** | 15 | 15/15 (100 %) | 15/15 (100 %) | 31/36 (86 %) | 10/10 (100 %) | 9/9 (100 %) | — | $0.0033 | 16.8 | 22.8 | 7.13 |

Pasa: el criterio de la categoría (ver `docs/fase-7-evals.md`). Citas: precisión = páginas citadas que son aceptables; recall = páginas requeridas que se citaron. Latencia con varios casos en paralelo en la misma máquina.

## Búsqueda (sin Claude)

- Recall@5: 3/3 (100 %) · MRR: 0.567
- Fuera del top 5: ninguno

## Órdenes

- Falsas alarmas (orden propuesta sin pedirla): 0/14 (0 %)
- Pedidas y no propuestas: 0/1 (0 %)

## Números sin verificar

- Números revisados: 141 en 15 casos; no verificados: 3/141 (2 %)
  - man-01: 90
  - man-08: 12.8
  - his-09: 24

## Fallas

Ninguna.
