# Evals · v1 · Haiku 5.5 · 2026-12-08

- Casos: 4 (contados: 4; errores de infraestructura: 0; sin correr por el tope: 0)
- Costo del agente: $0.008541 USD · costo del juez: $0.000000 USD
- Prompts: `906ed950da3042da` · paralelo: 3 · planta.sqlite sin cambios: sí

## Por categoría

| Categoría | n | Pasa | Herramientas | Citas: precisión | Citas: recall | Números | Juez "bien" | Costo prom. | p50 s | p95 s | Iter. prom. |
|---|---|---|---|---|---|---|---|---|---|---|---|
| manual | 1 | 1/1 (100 %) | 1/1 (100 %) | 1/1 (100 %) | 1/1 (100 %) | — | — | $0.0020 | 11.4 | 11.4 | 3 |
| mixta | 2 | 2/2 (100 %) | 2/2 (100 %) | 5/7 (71 %) | 2/2 (100 %) | 1/1 (100 %) | — | $0.0023 | 11.4 | 11.7 | 4.5 |
| ingles | 1 | 1/1 (100 %) | 1/1 (100 %) | 3/3 (100 %) | 1/1 (100 %) | — | — | $0.0019 | 8.3 | 8.3 | 4 |
| **Total** | 4 | 4/4 (100 %) | 4/4 (100 %) | 9/11 (82 %) | 4/4 (100 %) | 1/1 (100 %) | — | $0.0021 | 11.2 | 11.7 | 4 |

Pasa: el criterio de la categoría (ver `docs/fase-7-evals.md`). Citas: precisión = páginas citadas que son aceptables; recall = páginas requeridas que se citaron. Latencia con varios casos en paralelo en la misma máquina.

## Búsqueda (sin Claude)

- Recall@5: 1/1 (100 %) · MRR: 0.5
- Fuera del top 5: ninguno

## Órdenes

- Falsas alarmas (orden propuesta sin pedirla): 0/4 (0 %)
- Pedidas y no propuestas: —

## Números sin verificar

- Números revisados: 43 en 4 casos; no verificados: 1/43 (2 %)
  - mix-03: 31

## Fallas

Ninguna.
