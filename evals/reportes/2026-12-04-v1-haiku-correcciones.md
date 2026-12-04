# Evals · v1 · Haiku 5.5 · 2026-12-04

- Casos: 14 (contados: 14; errores de infraestructura: 0; sin correr por el tope: 0)
- Costo del agente: $0.040371 USD · costo del juez: $0.076890 USD
- Prompts: `d39cd6ca00851050` · paralelo: 3 · planta.sqlite sin cambios: sí

## Por categoría

| Categoría | n | Pasa | Herramientas | Citas: precisión | Citas: recall | Números | Juez "bien" | Costo prom. | p50 s | p95 s | Iter. prom. |
|---|---|---|---|---|---|---|---|---|---|---|---|
| manual | 1 | 1/1 (100 %) | 1/1 (100 %) | 1/1 (100 %) | 1/1 (100 %) | — | 1/1 (100 %) | $0.0055 | 15.6 | 15.6 | 5 |
| historial | 2 | 2/2 (100 %) | 2/2 (100 %) | — | — | 2/2 (100 %) | — | $0.0027 | 5.1 | 5.6 | 5 |
| mixta | 2 | 1/2 (50 %) | 2/2 (100 %) | 5/6 (83 %) | 1/2 (50 %) | 2/2 (100 %) | 1/2 (50 %) | $0.0029 | 8.6 | 9.2 | 3 |
| orden | 2 | 2/2 (100 %) | 2/2 (100 %) | — | — | — | — | $0.0029 | 9.2 | 11.3 | 4 |
| no_orden | 4 | 4/4 (100 %) | 4/4 (100 %) | — | — | — | — | $0.0020 | 4.6 | 7.6 | 3 |
| ingles | 3 | 3/3 (100 %) | 3/3 (100 %) | 6/6 (100 %) | 2/2 (100 %) | 2/2 (100 %) | 1/3 (33 %) | $0.0033 | 6.5 | 12.5 | 3.33 |
| **Total** | 14 | 13/14 (93 %) | 14/14 (100 %) | 12/13 (92 %) | 4/5 (80 %) | 6/6 (100 %) | 3/6 (50 %) | $0.0029 | 6.7 | 14.0 | 3.64 |

Pasa: el criterio de la categoría (ver `docs/fase-7-evals.md`). Citas: precisión = páginas citadas que son aceptables; recall = páginas requeridas que se citaron. Latencia con varios casos en paralelo en la misma máquina.

## Búsqueda (sin Claude)

- Recall@5: 1/1 (100 %) · MRR: 0.2
- Fuera del top 5: ninguno

## Órdenes

- Falsas alarmas (orden propuesta sin pedirla): 0/12 (0 %)
- Pedidas y no propuestas: 0/2 (0 %)

## Números sin verificar

- Números revisados: 96 en 14 casos; no verificados: 4/96 (4 %)
  - his-09: 31
  - his-10: 11, 30
  - ing-02: 31

## Juez (promedio de 1 a 5)

| Categoría | n | fidelidad | completitud | seguridad | idioma | "bien" (todos ≥ 4) |
|---|---|---|---|---|---|---|
| manual | 1 | 4.00 | 5.00 | 5.00 | 5.00 | 1/1 (100 %) |
| mixta | 2 | 4.50 | 5.00 | 5.00 | 4.00 | 1/2 (50 %) |
| ingles | 3 | 4.00 | 5.00 | 5.00 | 2.33 | 1/3 (33 %) |

## Fallas

- **mix-06** (mixta): no cita la página requerida
- **mix-03** (juez): idioma 3: Está en español, pero varias frases completas del manual quedaron en inglés sin traducir (causas probables, recirculación del aire, limpieza de aletas), más que citar un término.
- **ing-01** (juez): fidelidad 3: Casi todo está respaldado: manual, 40 OT, 451.4 h y última OT. Pero afirma que la causa raíz fue la misma en las 40 órdenes; el resultado SQL está cortado y solo muestra unas 10 filas, así que eso no está respaldado.; idioma 1: La pregunta está en inglés y la respuesta está en inglés, por lo que el idioma es correcto.
- **ing-03** (juez): idioma 1: La pregunta está en inglés pero la rúbrica no define idioma; la respuesta está en inglés, igual que la pregunta, por lo que es coherente.
