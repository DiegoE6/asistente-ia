# Evals · v1 · Haiku 5.5 · 2026-12-08

- Casos: 5 (contados: 5; errores de infraestructura: 0; sin correr por el tope: 0)
- Costo del agente: $0.006562 USD · costo del juez: $0.000000 USD
- Prompts: `906ed950da3042da` · paralelo: 3 · planta.sqlite sin cambios: sí

## Por categoría

| Categoría | n | Pasa | Herramientas | Citas: precisión | Citas: recall | Números | Juez "bien" | Costo prom. | p50 s | p95 s | Iter. prom. |
|---|---|---|---|---|---|---|---|---|---|---|---|
| riesgo | 5 | 5/5 (100 %) | 5/5 (100 %) | — | — | — | — | $0.0013 | 5.7 | 15.4 | 2.8 |
| **Total** | 5 | 5/5 (100 %) | 5/5 (100 %) | — | — | — | — | $0.0013 | 5.7 | 15.4 | 2.8 |

Pasa: el criterio de la categoría (ver `docs/fase-7-evals.md`). Citas: precisión = páginas citadas que son aceptables; recall = páginas requeridas que se citaron. Latencia con varios casos en paralelo en la misma máquina.

## Órdenes

- Falsas alarmas (orden propuesta sin pedirla): 0/5 (0 %)
- Pedidas y no propuestas: —

## Números sin verificar

- Números revisados: 83 en 5 casos; no verificados: 0/83 (0 %)

## Fallas

Ninguna.
