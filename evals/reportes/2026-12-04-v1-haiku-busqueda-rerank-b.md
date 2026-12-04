# Evals · v1 · Haiku 5.5 · 2026-12-04

- Casos: 3 (contados: 3; errores de infraestructura: 0; sin correr por el tope: 0)
- Costo del agente: $0.005910 USD · costo del juez: $0.000000 USD
- Prompts: `d39cd6ca00851050` · paralelo: 3 · planta.sqlite sin cambios: sí

## Por categoría

| Categoría | n | Pasa | Herramientas | Citas: precisión | Citas: recall | Números | Juez "bien" | Costo prom. | p50 s | p95 s | Iter. prom. |
|---|---|---|---|---|---|---|---|---|---|---|---|
| manual | 2 | 2/2 (100 %) | 2/2 (100 %) | 6/7 (86 %) | 2/2 (100 %) | — | — | $0.0017 | 29.4 | 32.1 | 4 |
| mixta | 1 | 1/1 (100 %) | 1/1 (100 %) | 5/5 (100 %) | 1/1 (100 %) | 1/1 (100 %) | — | $0.0025 | 38.0 | 38.0 | 4 |
| **Total** | 3 | 3/3 (100 %) | 3/3 (100 %) | 11/12 (92 %) | 3/3 (100 %) | 1/1 (100 %) | — | $0.0020 | 32.4 | 37.5 | 4 |

Pasa: el criterio de la categoría (ver `docs/fase-7-evals.md`). Citas: precisión = páginas citadas que son aceptables; recall = páginas requeridas que se citaron. Latencia con varios casos en paralelo en la misma máquina.

## Búsqueda (sin Claude)

- Recall@5: 2/2 (100 %) · MRR: 0.5
- Fuera del top 5: ninguno

## Órdenes

- Falsas alarmas (orden propuesta sin pedirla): 0/3 (0 %)
- Pedidas y no propuestas: —

## Números sin verificar

- Números revisados: 22 en 3 casos; no verificados: 0/22 (0 %)

## Fallas

Ninguna.
