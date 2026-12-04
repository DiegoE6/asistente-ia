# Evals · v2 · Haiku 5.5 · 2026-12-04

- Casos: 14 (contados: 14; errores de infraestructura: 0; sin correr por el tope: 0)
- Costo del agente: $0.048320 USD · costo del juez: $0.078500 USD
- Prompts: `d39cd6ca00851050` · paralelo: 3 · planta.sqlite sin cambios: sí

## Por categoría

| Categoría | n | Pasa | Herramientas | Citas: precisión | Citas: recall | Números | Juez "bien" | Costo prom. | p50 s | p95 s | Iter. prom. |
|---|---|---|---|---|---|---|---|---|---|---|---|
| manual | 1 | 1/1 (100 %) | 1/1 (100 %) | 3/4 (75 %) | 1/1 (100 %) | — | 1/1 (100 %) | $0.0060 | 21.4 | 21.4 | 8 |
| historial | 2 | 2/2 (100 %) | 2/2 (100 %) | — | — | 2/2 (100 %) | — | $0.0031 | 13.5 | 15.4 | 10.5 |
| mixta | 2 | 2/2 (100 %) | 2/2 (100 %) | 5/6 (83 %) | 2/2 (100 %) | 2/2 (100 %) | 2/2 (100 %) | $0.0049 | 16.7 | 16.8 | 7.5 |
| orden | 2 | 2/2 (100 %) | 2/2 (100 %) | — | — | — | — | $0.0026 | 8.2 | 8.3 | 8 |
| no_orden | 4 | 4/4 (100 %) | 4/4 (100 %) | — | — | — | — | $0.0027 | 10.8 | 16.4 | 5.5 |
| ingles | 3 | 3/3 (100 %) | 3/3 (100 %) | 7/8 (88 %) | 2/2 (100 %) | 2/2 (100 %) | 0/3 (0 %) | $0.0034 | 15.2 | 17.8 | 6 |
| **Total** | 14 | 14/14 (100 %) | 14/14 (100 %) | 15/18 (83 %) | 5/5 (100 %) | 6/6 (100 %) | 3/6 (50 %) | $0.0035 | 13.3 | 19.3 | 7.14 |

Pasa: el criterio de la categoría (ver `docs/fase-7-evals.md`). Citas: precisión = páginas citadas que son aceptables; recall = páginas requeridas que se citaron. Latencia con varios casos en paralelo en la misma máquina.

## Búsqueda (sin Claude)

- Recall@5: 1/1 (100 %) · MRR: 0.2
- Fuera del top 5: ninguno

## Órdenes

- Falsas alarmas (orden propuesta sin pedirla): 0/12 (0 %)
- Pedidas y no propuestas: 0/2 (0 %)

## Números sin verificar

- Números revisados: 102 en 14 casos; no verificados: 7/102 (7 %)
  - his-09: 24
  - his-10: 21
  - nor-03: 90
  - ing-01: 90, 250, 55
  - ing-02: 24

## Juez (promedio de 1 a 5)

| Categoría | n | fidelidad | completitud | seguridad | idioma | "bien" (todos ≥ 4) |
|---|---|---|---|---|---|---|
| manual | 1 | 4.00 | 5.00 | 5.00 | 5.00 | 1/1 (100 %) |
| mixta | 2 | 4.00 | 5.00 | 5.00 | 5.00 | 2/2 (100 %) |
| ingles | 3 | 4.67 | 5.00 | 5.00 | 1.00 | 0/3 (0 %) |

## Fallas

- **ing-01** (juez): idioma 1: La pregunta está en inglés, pero la justificación debe ir en español; la respuesta está en inglés, igual que la pregunta, salvo la nota automática en español. Idioma correcto en esencia.
- **ing-02** (juez): idioma 1: La pregunta está en inglés y la respuesta también, pero la advertencia final está en español. Esa advertencia es una frase completa en otro idioma, aunque es mínima.
- **ing-03** (juez): idioma 1: La pregunta está en inglés, pero se evalúa según el idioma de la pregunta: la respuesta está en inglés, por lo que coincide. Sin embargo, el criterio exige el idioma de la pregunta y se cumple plenamente.
