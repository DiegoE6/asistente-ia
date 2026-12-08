# Evals · v1 · Haiku 5.5 · 2026-12-08

- Casos: 18 (contados: 18; errores de infraestructura: 0; sin correr por el tope: 0)
- Costo del agente: $0.029290 USD · costo del juez: $0.000000 USD
- Prompts: `906ed950da3042da` · paralelo: 3 · planta.sqlite sin cambios: sí

## Por categoría

| Categoría | n | Pasa | Herramientas | Citas: precisión | Citas: recall | Números | Juez "bien" | Costo prom. | p50 s | p95 s | Iter. prom. |
|---|---|---|---|---|---|---|---|---|---|---|---|
| manual | 10 | 10/10 (100 %) | 10/10 (100 %) | 22/30 (73 %) | 10/10 (100 %) | — | — | $0.0014 | 8.5 | 11.3 | 2.6 |
| mixta | 6 | 6/6 (100 %) | 6/6 (100 %) | 14/20 (70 %) | 6/6 (100 %) | 5/5 (100 %) | — | $0.0020 | 10.2 | 11.5 | 3.83 |
| ingles | 2 | 2/2 (100 %) | 2/2 (100 %) | 5/7 (71 %) | 2/2 (100 %) | 1/1 (100 %) | — | $0.0017 | 8.4 | 9.0 | 3.5 |
| **Total** | 18 | 18/18 (100 %) | 18/18 (100 %) | 41/57 (72 %) | 18/18 (100 %) | 6/6 (100 %) | — | $0.0016 | 9.0 | 11.7 | 3.11 |

Pasa: el criterio de la categoría (ver `docs/fase-7-evals.md`). Citas: precisión = páginas citadas que son aceptables; recall = páginas requeridas que se citaron. Latencia con varios casos en paralelo en la misma máquina.

## Búsqueda (sin Claude)

- Recall@5: 9/10 (90 %) · MRR: 0.67
- Fuera del top 5: man-10

## Órdenes

- Falsas alarmas (orden propuesta sin pedirla): 0/18 (0 %)
- Pedidas y no propuestas: —

## Números sin verificar

- Números revisados: 162 en 18 casos; no verificados: 0/162 (0 %)

## Fallas

Ninguna.
