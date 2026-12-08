# Evals · v1 · Haiku 5.5 · 2026-12-08

- Casos: 4 (contados: 4; errores de infraestructura: 0; sin correr por el tope: 0)
- Costo del agente: $0.009926 USD · costo del juez: $0.000000 USD
- Prompts: `906ed950da3042da` · paralelo: 3 · planta.sqlite sin cambios: sí

## Por categoría

| Categoría | n | Pasa | Herramientas | Citas: precisión | Citas: recall | Números | Juez "bien" | Costo prom. | p50 s | p95 s | Iter. prom. |
|---|---|---|---|---|---|---|---|---|---|---|---|
| manual | 1 | 0/1 (0 %) | 1/1 (100 %) | 1/1 (100 %) | 0/1 (0 %) | — | — | $0.0025 | 10.3 | 10.3 | 3 |
| mixta | 2 | 1/2 (50 %) | 2/2 (100 %) | 6/9 (67 %) | 1/2 (50 %) | 1/1 (100 %) | — | $0.0028 | 10.7 | 11.1 | 5 |
| ingles | 1 | 1/1 (100 %) | 1/1 (100 %) | 1/1 (100 %) | 1/1 (100 %) | — | — | $0.0018 | 8.3 | 8.3 | 4 |
| **Total** | 4 | 2/4 (50 %) | 4/4 (100 %) | 8/11 (73 %) | 2/4 (50 %) | 1/1 (100 %) | — | $0.0025 | 10.2 | 11.0 | 4.25 |

Pasa: el criterio de la categoría (ver `docs/fase-7-evals.md`). Citas: precisión = páginas citadas que son aceptables; recall = páginas requeridas que se citaron. Latencia con varios casos en paralelo en la misma máquina.

## Búsqueda (sin Claude)

- Recall@5: 1/1 (100 %) · MRR: 0.5
- Fuera del top 5: ninguno

## Órdenes

- Falsas alarmas (orden propuesta sin pedirla): 0/4 (0 %)
- Pedidas y no propuestas: —

## Números sin verificar

- Números revisados: 37 en 4 casos; no verificados: 0/37 (0 %)

## Fallas

- **man-01** (manual): no cita la página requerida
- **mix-03** (mixta): no cita la página requerida
