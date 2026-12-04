# Evals · v2 · Haiku 5.5 · 2026-12-04

- Casos: 12 (contados: 12; errores de infraestructura: 0; sin correr por el tope: 0)
- Costo del agente: $0.046879 USD · costo del juez: $0.092724 USD
- Prompts: `5dbe61b6b88c853d` · paralelo: 3 · planta.sqlite sin cambios: sí

## Por categoría

| Categoría | n | Pasa | Herramientas | Citas: precisión | Citas: recall | Números | Juez "bien" | Costo prom. | p50 s | p95 s | Iter. prom. |
|---|---|---|---|---|---|---|---|---|---|---|---|
| manual | 4 | 4/4 (100 %) | 4/4 (100 %) | 8/9 (89 %) | 4/4 (100 %) | — | 1/4 (25 %) | $0.0054 | 20.2 | 24.7 | 7.25 |
| historial | 5 | 5/5 (100 %) | 5/5 (100 %) | — | — | 5/5 (100 %) | — | $0.0017 | 6.1 | 10.0 | 5 |
| mixta | 3 | 3/3 (100 %) | 3/3 (100 %) | 9/12 (75 %) | 3/3 (100 %) | 3/3 (100 %) | 1/3 (33 %) | $0.0056 | 18.7 | 21.2 | 8 |
| **Total** | 12 | 12/12 (100 %) | 12/12 (100 %) | 17/21 (81 %) | 7/7 (100 %) | 8/8 (100 %) | 2/7 (29 %) | $0.0039 | 16.0 | 23.3 | 6.5 |

Pasa: el criterio de la categoría (ver `docs/fase-7-evals.md`). Citas: precisión = páginas citadas que son aceptables; recall = páginas requeridas que se citaron. Latencia con varios casos en paralelo en la misma máquina.

## Búsqueda (sin Claude)

- Recall@5: 4/4 (100 %) · MRR: 0.508
- Fuera del top 5: ninguno

## Órdenes

- Falsas alarmas (orden propuesta sin pedirla): 0/12 (0 %)
- Pedidas y no propuestas: —

## Números sin verificar

- Números revisados: 154 en 12 casos; no verificados: 9/154 (6 %)
  - man-03: 127.25, 251, 153, 202, 180, 277, 149
  - his-03: 54
  - mix-01: 206.1

## Juez (promedio de 1 a 5)

| Categoría | n | fidelidad | completitud | seguridad | idioma | "bien" (todos ≥ 4) |
|---|---|---|---|---|---|---|
| manual | 4 | 3.00 | 4.50 | 4.75 | 4.50 | 1/4 (25 %) |
| mixta | 3 | 3.00 | 4.67 | 5.00 | 5.00 | 1/3 (33 %) |

## Fallas

- **man-03** (juez): fidelidad 2: El manual (4,000 h o 0.8 bar) y la refacción SEP-HC55 están respaldados. Pero los intervalos en días (127.25, 202, etc.) y los conteos de cambios por compresor no se ven en las filas truncadas; la afirmación de que no hay preventivas es dudosa.
- **man-06** (juez): fidelidad 3: Manual y SQL respaldan E-345, pasos, refacción y 4 órdenes de 2026. Pero las filas están truncadas: el conteo por equipo, fechas extremas y rango 1.3–6.2 h no se pueden verificar. Además, la mención del boletín SB-07 no aparece en las fuentes.
- **man-08** (juez): fidelidad 3: Manual y stock respaldados. Pero CO-02 con 2 órdenes E-280, CO-01 con 5, OT-2026-0123 y 'ninguna abierta' no se ven en las filas truncadas; son afirmaciones no verificables. Además la alarma E-280 se asume sin confirmar.; idioma 3: Está en español, pero incluye frases completas en inglés del manual ('Check in this order...', 'Clean the strainer; replace...') sin traducir, más allá de citar términos.
- **mix-01** (juez): fidelidad 3: Pasos del manual y el conteo de 18 son fieles. Pero el total 206.1 h y 'las 18 con la misma causa' no se pueden verificar: el resultado está truncado en 12 filas. La mención de SB-07 no aparece en las fuentes.
- **mix-03** (juez): fidelidad 2: Dice 7 órdenes con fechas y horas, pero la consulta muestra solo 20 de 31 filas; OT-2025-0056, 0129 y 0157 no aparecen. También afirma 'abiertas' sin respaldo y 'hasta hoy 2026-12-04' no consta.
