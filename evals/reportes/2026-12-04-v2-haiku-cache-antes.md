# Evals · v2 · Haiku 5.5 · 2026-12-04

- Casos: 15 (contados: 15; errores de infraestructura: 0; sin correr por el tope: 0)
- Costo del agente: $0.057674 USD · costo del juez: $0.000000 USD
- Prompts: `d39cd6ca00851050` · paralelo: 3 · planta.sqlite sin cambios: sí

## Por categoría

| Categoría | n | Pasa | Herramientas | Citas: precisión | Citas: recall | Números | Juez "bien" | Costo prom. | p50 s | p95 s | Iter. prom. |
|---|---|---|---|---|---|---|---|---|---|---|---|
| manual | 3 | 3/3 (100 %) | 3/3 (100 %) | 6/7 (86 %) | 3/3 (100 %) | — | — | $0.0042 | 16.9 | 20.9 | 5.67 |
| historial | 3 | 3/3 (100 %) | 3/3 (100 %) | — | — | 3/3 (100 %) | — | $0.0022 | 9.2 | 14.6 | 6.67 |
| mixta | 6 | 4/6 (67 %) | 6/6 (100 %) | 17/20 (85 %) | 4/6 (67 %) | 5/5 (100 %) | — | $0.0047 | 17.1 | 24.1 | 7.83 |
| orden | 1 | 1/1 (100 %) | 1/1 (100 %) | — | — | — | — | $0.0023 | 7.4 | 7.4 | 8 |
| sin_respuesta | 1 | 1/1 (100 %) | 1/1 (100 %) | — | — | — | — | $0.0028 | 12.7 | 12.7 | 5 |
| ingles | 1 | 1/1 (100 %) | 1/1 (100 %) | 5/6 (83 %) | 1/1 (100 %) | 1/1 (100 %) | — | $0.0050 | 16.3 | 16.3 | 8 |
| **Total** | 15 | 13/15 (87 %) | 15/15 (100 %) | 28/33 (85 %) | 8/10 (80 %) | 9/9 (100 %) | — | $0.0038 | 15.3 | 22.6 | 7 |

Pasa: el criterio de la categoría (ver `docs/fase-7-evals.md`). Citas: precisión = páginas citadas que son aceptables; recall = páginas requeridas que se citaron. Latencia con varios casos en paralelo en la misma máquina.

## Búsqueda (sin Claude)

- Recall@5: 3/3 (100 %) · MRR: 0.567
- Fuera del top 5: ninguno

## Órdenes

- Falsas alarmas (orden propuesta sin pedirla): 0/14 (0 %)
- Pedidas y no propuestas: 0/1 (0 %)

## Números sin verificar

- Números revisados: 112 en 15 casos; no verificados: 5/112 (4 %)
  - his-01: 39
  - his-09: 24, 26
  - mix-05: 2025, 14

## Fallas

- **mix-03** (mixta): no cita la página requerida
- **mix-04** (mixta): no cita la página requerida
