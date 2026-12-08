# Evals · v1 · Haiku 5.5 · 2026-12-08

- Casos: 4 (contados: 4; errores de infraestructura: 0; sin correr por el tope: 0)
- Costo del agente: $0.007228 USD · costo del juez: $0.000000 USD
- Prompts: `906ed950da3042da` · paralelo: 3 · planta.sqlite sin cambios: sí

## Por categoría

| Categoría | n | Pasa | Herramientas | Citas: precisión | Citas: recall | Números | Juez "bien" | Costo prom. | p50 s | p95 s | Iter. prom. |
|---|---|---|---|---|---|---|---|---|---|---|---|
| manual | 1 | 0/1 (0 %) | 1/1 (100 %) | 1/1 (100 %) | 0/1 (0 %) | — | — | $0.0010 | 7.6 | 7.6 | 2 |
| mixta | 2 | 1/2 (50 %) | 2/2 (100 %) | 2/5 (40 %) | 1/2 (50 %) | 1/1 (100 %) | — | $0.0024 | 10.9 | 10.9 | 4.5 |
| ingles | 1 | 1/1 (100 %) | 1/1 (100 %) | 2/3 (67 %) | 1/1 (100 %) | — | — | $0.0015 | 8.4 | 8.4 | 3 |
| **Total** | 4 | 2/4 (50 %) | 4/4 (100 %) | 5/9 (56 %) | 2/4 (50 %) | 1/1 (100 %) | — | $0.0018 | 9.6 | 10.9 | 3.5 |

Pasa: el criterio de la categoría (ver `docs/fase-7-evals.md`). Citas: precisión = páginas citadas que son aceptables; recall = páginas requeridas que se citaron. Latencia con varios casos en paralelo en la misma máquina.

## Búsqueda (sin Claude)

- Recall@5: 1/1 (100 %) · MRR: 0.5
- Fuera del top 5: ninguno

## Órdenes

- Falsas alarmas (orden propuesta sin pedirla): 0/4 (0 %)
- Pedidas y no propuestas: —

## Números sin verificar

- Números revisados: 40 en 4 casos; no verificados: 0/40 (0 %)

## Fallas

- **man-01** (manual): no cita la página requerida
- **mix-05** (mixta): no cita la página requerida
