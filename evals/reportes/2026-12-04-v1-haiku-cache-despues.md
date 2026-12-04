# Evals · v1 · Haiku 5.5 · 2026-12-04

- Casos: 15 (contados: 15; errores de infraestructura: 0; sin correr por el tope: 0)
- Costo del agente: $0.026803 USD · costo del juez: $0.000000 USD
- Prompts: `d39cd6ca00851050` · paralelo: 3 · planta.sqlite sin cambios: sí

## Por categoría

| Categoría | n | Pasa | Herramientas | Citas: precisión | Citas: recall | Números | Juez "bien" | Costo prom. | p50 s | p95 s | Iter. prom. |
|---|---|---|---|---|---|---|---|---|---|---|---|
| manual | 3 | 3/3 (100 %) | 3/3 (100 %) | 8/10 (80 %) | 3/3 (100 %) | — | — | $0.0031 | 21.9 | 21.9 | 4 |
| historial | 3 | 3/3 (100 %) | 3/3 (100 %) | — | — | 3/3 (100 %) | — | $0.0007 | 3.9 | 5.2 | 3.67 |
| mixta | 6 | 5/6 (83 %) | 6/6 (100 %) | 11/15 (73 %) | 5/6 (83 %) | 5/5 (100 %) | — | $0.0018 | 8.6 | 10.6 | 3.5 |
| orden | 1 | 1/1 (100 %) | 1/1 (100 %) | — | — | — | — | $0.0018 | 10.1 | 10.1 | 3 |
| sin_respuesta | 1 | 1/1 (100 %) | 1/1 (100 %) | — | — | — | — | $0.0013 | 7.7 | 7.7 | 3 |
| ingles | 1 | 1/1 (100 %) | 1/1 (100 %) | 3/3 (100 %) | 1/1 (100 %) | 1/1 (100 %) | — | $0.0014 | 6.4 | 6.4 | 3 |
| **Total** | 15 | 14/15 (93 %) | 15/15 (100 %) | 22/28 (79 %) | 9/10 (90 %) | 9/9 (100 %) | — | $0.0018 | 8.6 | 21.9 | 3.53 |

Pasa: el criterio de la categoría (ver `docs/fase-7-evals.md`). Citas: precisión = páginas citadas que son aceptables; recall = páginas requeridas que se citaron. Latencia con varios casos en paralelo en la misma máquina.

## Búsqueda (sin Claude)

- Recall@5: 3/3 (100 %) · MRR: 0.567
- Fuera del top 5: ninguno

## Órdenes

- Falsas alarmas (orden propuesta sin pedirla): 0/14 (0 %)
- Pedidas y no propuestas: 0/1 (0 %)

## Números sin verificar

- Números revisados: 98 en 15 casos; no verificados: 2/98 (2 %)
  - man-05: 8.7
  - his-01: 31

## Fallas

- **mix-04** (mixta): no cita la página requerida
