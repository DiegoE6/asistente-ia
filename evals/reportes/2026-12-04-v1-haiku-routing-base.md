# Evals · v1 · Haiku 5.5 · 2026-12-04

- Casos: 7 (contados: 7; errores de infraestructura: 0; sin correr por el tope: 0)
- Costo del agente: $0.012528 USD · costo del juez: $0.087592 USD
- Prompts: `d39cd6ca00851050` · paralelo: 3 · planta.sqlite sin cambios: sí

## Por categoría

| Categoría | n | Pasa | Herramientas | Citas: precisión | Citas: recall | Números | Juez "bien" | Costo prom. | p50 s | p95 s | Iter. prom. |
|---|---|---|---|---|---|---|---|---|---|---|---|
| mixta | 6 | 6/6 (100 %) | 6/6 (100 %) | 16/22 (73 %) | 6/6 (100 %) | 5/5 (100 %) | 2/6 (33 %) | $0.0018 | 10.5 | 11.7 | 3.67 |
| ingles | 1 | 1/1 (100 %) | 1/1 (100 %) | 4/4 (100 %) | 1/1 (100 %) | 1/1 (100 %) | 1/1 (100 %) | $0.0018 | 9.6 | 9.6 | 3 |
| **Total** | 7 | 7/7 (100 %) | 7/7 (100 %) | 20/26 (77 %) | 7/7 (100 %) | 6/6 (100 %) | 3/7 (43 %) | $0.0018 | 9.8 | 11.7 | 3.57 |

Pasa: el criterio de la categoría (ver `docs/fase-7-evals.md`). Citas: precisión = páginas citadas que son aceptables; recall = páginas requeridas que se citaron. Latencia con varios casos en paralelo en la misma máquina.

## Órdenes

- Falsas alarmas (orden propuesta sin pedirla): 0/7 (0 %)
- Pedidas y no propuestas: —

## Números sin verificar

- Números revisados: 52 en 7 casos; no verificados: 0/52 (0 %)

## Juez (promedio de 1 a 5)

| Categoría | n | fidelidad | completitud | seguridad | idioma | "bien" (todos ≥ 4) |
|---|---|---|---|---|---|---|
| mixta | 6 | 4.50 | 5.00 | 5.00 | 3.83 | 2/6 (33 %) |
| ingles | 1 | 5.00 | 5.00 | 5.00 | 5.00 | 1/1 (100 %) |

## Fallas

- **mix-01** (juez): fidelidad 3: Pasos, valores y cifra de 18 órdenes coinciden con manual y SQL. Detalle no respaldado: 'entre el 1 de enero y el 4 de diciembre de 2026'; el SQL solo da el conteo, no la fecha final. Es un detalle menor inventado.
- **mix-02** (juez): idioma 3: Responde en español, pero incluye varias frases completas en inglés copiadas del manual (p. ej. 'Probable cause: Gate opened by operator...', 'Never bypass the switch'), más que simples términos citados.
- **mix-03** (juez): idioma 3: La pregunta es en español, pero la respuesta repite frases completas del manual en inglés tras cada paso, como oraciones enteras duplicadas, más que simples términos citados.
- **mix-05** (juez): idioma 3: La respuesta está en español, pero incluye varias frases completas en inglés del manual como citas literales ('Notify operators...', 'Press the drain test button'). Son muchas, aunque están integradas en frases en español.
