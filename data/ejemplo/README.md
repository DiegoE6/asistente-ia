# Datos de ejemplo

Todo es **ficticio**: una planta de plásticos en Monterrey con equipos de la marca inventada
**Halverd** (y otros fabricantes también inventados). Se sube al repo para que cualquiera pueda
probar el proyecto sin correr los scripts.

| Archivo | Qué es | Cómo se regenera |
|---|---|---|
| `planta.sqlite` | Historial de mantenimiento de dos años (dic 2024 a nov 2026) | `uv run python -m scripts.generar_planta_ejemplo` |
| `manuales/*.pdf` | 3 manuales en inglés: extrusora HX-90, inyectora HM-250, compresor HC-55 | `uv run python -m scripts.generar_manuales_ejemplo` |

La base se genera con una semilla fija (42): con la misma semilla siempre sale igual.
El catálogo compartido (`scripts/catalogo_ejemplo.py`) asegura que los códigos de alarma y los
números de parte de la base coincidan con los de los manuales.

## Tablas de `planta.sqlite`

| Tabla | Filas | Contenido |
|---|---|---|
| `equipos` | 15 | EX-01..04 extrusoras, IN-01..04 inyectoras, CO-01/02 compresores, CH-01 chiller, TE-01 torre de enfriamiento, SE-01 secador, BA-01 banda, MO-01 molino |
| `catalogo_alarmas` | 16 | Códigos E-xxx por modelo (HX-90, HM-250, HC-55) con severidad |
| `tecnicos` | 10 | Con turno (matutino, vespertino, nocturno) y especialidad |
| `refacciones` | 60 | Número de parte, costo en MXN y stock |
| `ordenes_trabajo` | 580 | Correctivas, preventivas y predictivas, con técnico, fechas, horas de paro, causa raíz y solución |
| `consumo_refacciones` | ~630 | Qué refacciones se usaron en cada orden |

Relaciones: `ordenes_trabajo.equipo` → `equipos.codigo`, `ordenes_trabajo.tecnico` →
`tecnicos.id`, `ordenes_trabajo.codigo_alarma` → `catalogo_alarmas.codigo`,
`consumo_refacciones.folio` → `ordenes_trabajo.folio`, `consumo_refacciones.numero_parte` →
`refacciones.numero_parte`. Las fechas son texto ISO (`2025-07-14 10:32:05`).

## Patrones puestos a propósito

Sirven para que el agente los descubra con SQL y para que las evals (fase 6) verifiquen que lo hizo.

1. **EX-03 falla mucho más que las otras extrusoras por la alarma E-214** (vibración o
   temperatura alta en el rodamiento 6316-C3 del motor principal). EX-03 tiene 40 órdenes con
   E-214; EX-01, EX-02 y EX-04 tienen 0 o 1 cada una. EX-03 acumula ~595 horas de paro, más que
   cualquier otro equipo, y consume el rodamiento `ROD-6316-C3` en cada una. No es por edad:
   EX-01 y EX-02 son más viejas (2016) que EX-03 (2018). Sus predictivas de vibración reportan
   "Vibración elevada en rodamiento lado acople".
2. **Los compresores (CO-01, CO-02) fallan más en verano** (mayo a septiembre): 32 correctivas
   en esos meses contra 12 el resto del año, y casi la mitad de las de verano son E-150
   (temperatura de descarga alta).
3. **TEC-03 (Rosa Elena Garza) cierra las órdenes en menos de la mitad del tiempo**: ~2.4 h
   promedio de apertura a cierre, contra ~5.5-6 h de los demás técnicos de su turno (matutino).
4. **Las preventivas siguen la criticidad**: equipos A cada mes, B cada 2 meses, C cada 3 meses.
5. **Las órdenes de la última semana siguen abiertas** (`abierta` o `en_proceso`, sin fecha de
   cierre ni causa raíz).

## Manuales

- Cada manual tiene especificaciones, seguridad (lockout/tagout), operación, plan de
  mantenimiento preventivo con frecuencias, tabla de códigos de alarma (causa y acción),
  troubleshooting paso a paso y refacciones recomendadas.
- El manual de la extrusora HX-90 explica qué revisar primero ante la alarma E-214 (páginas 6
  y 8) y trae una **página que es solo imagen** (página 10, "Figure 7-1"): no tiene texto
  seleccionable y la app la marca con `requiere_ocr = true`. Se lee con la visión de Claude
  en la fase 2.
- El metadato "Asunto" (subject) de cada PDF es el modelo del equipo; al arrancar, la app lo
  guarda como `equipo_modelo`.
