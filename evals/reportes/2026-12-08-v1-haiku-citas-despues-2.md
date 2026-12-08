# Evals · v1 · Haiku 5.5 · 2026-12-08

- Casos: 18 (contados: 18; errores de infraestructura: 0; sin correr por el tope: 0)
- Costo del agente: $0.031674 USD · costo del juez: $0.000000 USD
- Prompts: `906ed950da3042da` · paralelo: 3 · planta.sqlite sin cambios: sí

## Por categoría

| Categoría | n | Pasa | Herramientas | Citas: precisión | Citas: recall | Números | Juez "bien" | Costo prom. | p50 s | p95 s | Iter. prom. |
|---|---|---|---|---|---|---|---|---|---|---|---|
| manual | 10 | 9/10 (90 %) | 10/10 (100 %) | 24/30 (80 %) | 9/10 (90 %) | — | — | $0.0015 | 8.8 | 12.6 | 2.9 |
| mixta | 6 | 5/6 (83 %) | 6/6 (100 %) | 12/19 (63 %) | 5/6 (83 %) | 5/5 (100 %) | — | $0.0020 | 10.1 | 12.2 | 3.83 |
| ingles | 2 | 2/2 (100 %) | 2/2 (100 %) | 6/8 (75 %) | 2/2 (100 %) | 1/1 (100 %) | — | $0.0020 | 9.6 | 12.3 | 3.5 |
| **Total** | 18 | 16/18 (89 %) | 18/18 (100 %) | 42/57 (74 %) | 16/18 (89 %) | 6/6 (100 %) | — | $0.0018 | 9.6 | 12.6 | 3.28 |

Pasa: el criterio de la categoría (ver `docs/fase-7-evals.md`). Citas: precisión = páginas citadas que son aceptables; recall = páginas requeridas que se citaron. Latencia con varios casos en paralelo en la misma máquina.

## Búsqueda (sin Claude)

- Recall@5: 9/10 (90 %) · MRR: 0.67
- Fuera del top 5: man-10

## Órdenes

- Falsas alarmas (orden propuesta sin pedirla): 0/18 (0 %)
- Pedidas y no propuestas: —

## Números sin verificar

- Números revisados: 164 en 18 casos; no verificados: 0/164 (0 %)

## Fallas

- **man-02** (manual): no cita la página requerida
- **mix-04** (mixta): no cita la página requerida
