# Evals · v1 · Haiku 5.5 · 2026-12-04

- Casos: 12 (contados: 12; errores de infraestructura: 0; sin correr por el tope: 0)
- Costo del agente: $0.030577 USD · costo del juez: $0.078522 USD
- Prompts: `5dbe61b6b88c853d` · paralelo: 3 · planta.sqlite sin cambios: sí

## Por categoría

| Categoría | n | Pasa | Herramientas | Citas: precisión | Citas: recall | Números | Juez "bien" | Costo prom. | p50 s | p95 s | Iter. prom. |
|---|---|---|---|---|---|---|---|---|---|---|---|
| manual | 4 | 4/4 (100 %) | 4/4 (100 %) | 8/10 (80 %) | 4/4 (100 %) | — | 0/4 (0 %) | $0.0031 | 9.9 | 12.4 | 3.25 |
| historial | 5 | 5/5 (100 %) | 5/5 (100 %) | — | — | 5/5 (100 %) | — | $0.0015 | 3.1 | 4.6 | 3 |
| mixta | 3 | 1/3 (33 %) | 3/3 (100 %) | 2/2 (100 %) | 2/3 (67 %) | 2/3 (67 %) | 0/3 (0 %) | $0.0035 | 10.7 | 11.1 | 3.33 |
| **Total** | 12 | 10/12 (83 %) | 12/12 (100 %) | 10/12 (83 %) | 6/7 (86 %) | 7/8 (88 %) | 0/7 (0 %) | $0.0025 | 8.8 | 11.9 | 3.17 |

Pasa: el criterio de la categoría (ver `docs/fase-7-evals.md`). Citas: precisión = páginas citadas que son aceptables; recall = páginas requeridas que se citaron. Latencia con varios casos en paralelo en la misma máquina.

## Búsqueda (sin Claude)

- Recall@5: 4/4 (100 %) · MRR: 0.508
- Fuera del top 5: ninguno

## Órdenes

- Falsas alarmas (orden propuesta sin pedirla): 0/12 (0 %)
- Pedidas y no propuestas: —

## Números sin verificar

- Números revisados: 115 en 12 casos; no verificados: 5/115 (4 %) (aproximado en v1: solo hay la muestra del SQL)
  - his-04: 31
  - his-08: 249, 90
  - mix-06: 175, 33.4

## Juez (promedio de 1 a 5)

| Categoría | n | fidelidad | completitud | seguridad | idioma | "bien" (todos ≥ 4) |
|---|---|---|---|---|---|---|
| manual | 4 | 2.75 | 4.75 | 5.00 | 4.75 | 0/4 (0 %) |
| mixta | 3 | 2.33 | 4.00 | 4.67 | 5.00 | 0/3 (0 %) |

## Fallas

- **mix-03** (mixta): no da el valor esperado (12)
- **mix-06** (mixta): no cita la página requerida
- **man-01** (juez): fidelidad 3: Pasos y cifras coinciden con el manual y la base. Pero afirma que la causa es 'siempre lubricación' y que falla tras cada reemplazo, y solo se vieron 5 de 40 órdenes; además cita la sección 6.3 correctamente.
- **man-03** (juez): fidelidad 2: Intervalo, 0.8 bar, E-160 y SEP-HC55 están respaldados. Pero afirma que el manual "aclara que es un documento ficticio de un proyecto demo", lo cual no aparece en las fuentes; además la conversión a 8 meses no figura (aunque es cálculo correcto).
- **man-06** (juez): fidelidad 3: Manual y conteos coinciden con las fuentes. Pero el resultado SQL aparece truncado: la fecha inicial 2024-12-18 y 'en todas' la causa raíz no se pueden verificar. Además cita [1] para el historial, error de citación.
- **man-08** (juez): fidelidad 3: Los datos del manual y del historial coinciden con las fuentes. Pero el usuario no mencionó ninguna alarma; asumir E-280 es una suposición. Además, la recomendación de revisar calidad del aire o frecuencia de purga no está en las fuentes.
- **mix-01** (juez): fidelidad 3: Manual y conteo (18 filas) coinciden, pero el resultado SQL está truncado: el rango final OT-2026-0244, 2026-11-06, el máximo de 17.2 h y que las 18 sean idénticas no se pueden verificar en las fuentes visibles.
- **mix-03** (juez): fidelidad 3: Pasos del manual y OT de E-150 coinciden. Pero el conteo de 11 y '5 E-280' no se verifica: la salida está truncada tras OT-0247 y hay 12 filas. Se afirma sin ver todas las filas.
- **mix-06** (juez): fidelidad 1: El SQL sustenta las 5 OT, fechas, horas y causa raíz. Pero no hay fragmentos de manual en las fuentes: LOTO, causas de E-221, pasos, 175 bar y plan preventivo se citan sin respaldo. Es invención grave.; completitud 2: El conteo de alarmas está bien respondido con datos reales. La parte de qué revisar según el manual se contestó con contenido inventado, en vez de decir que el manual no se encontró.
