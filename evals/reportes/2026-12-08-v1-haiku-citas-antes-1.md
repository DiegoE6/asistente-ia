# Evals · v1 · Haiku 5.5 · 2026-12-08

- Casos: 18 (contados: 18; errores de infraestructura: 0; sin correr por el tope: 0)
- Costo del agente: $0.033059 USD · costo del juez: $0.000000 USD
- Prompts: `906ed950da3042da` · paralelo: 3 · planta.sqlite sin cambios: sí

## Por categoría

| Categoría | n | Pasa | Herramientas | Citas: precisión | Citas: recall | Números | Juez "bien" | Costo prom. | p50 s | p95 s | Iter. prom. |
|---|---|---|---|---|---|---|---|---|---|---|---|
| manual | 10 | 9/10 (90 %) | 10/10 (100 %) | 21/28 (75 %) | 9/10 (90 %) | — | — | $0.0018 | 9.2 | 13.7 | 2.8 |
| mixta | 6 | 6/6 (100 %) | 6/6 (100 %) | 15/21 (71 %) | 6/6 (100 %) | 5/5 (100 %) | — | $0.0020 | 9.5 | 10.6 | 4 |
| ingles | 2 | 2/2 (100 %) | 2/2 (100 %) | 4/5 (80 %) | 2/2 (100 %) | 1/1 (100 %) | — | $0.0015 | 8.4 | 10.4 | 3 |
| **Total** | 18 | 17/18 (94 %) | 18/18 (100 %) | 40/54 (74 %) | 17/18 (94 %) | 6/6 (100 %) | — | $0.0018 | 9.5 | 13.6 | 3.22 |

Pasa: el criterio de la categoría (ver `docs/fase-7-evals.md`). Citas: precisión = páginas citadas que son aceptables; recall = páginas requeridas que se citaron. Latencia con varios casos en paralelo en la misma máquina.

## Búsqueda (sin Claude)

- Recall@5: 9/10 (90 %) · MRR: 0.67
- Fuera del top 5: man-10

## Órdenes

- Falsas alarmas (orden propuesta sin pedirla): 0/18 (0 %)
- Pedidas y no propuestas: —

## Números sin verificar

- Números revisados: 180 en 18 casos; no verificados: 2/180 (1 %)
  - man-05: 8.7
  - mix-01: 31

## Fallas

- **man-10** (manual): no cita la página requerida
