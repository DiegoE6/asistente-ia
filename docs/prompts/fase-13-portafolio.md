# Fase 13 — Portafolio (cierre del proyecto)

Lee antes: `CLAUDE.md`, `docs/00-plan-general.md`, `docs/investigacion-vacantes.md` y todas las
notas de fase (`docs/fase-*.md`), en especial las 7, 11 y 12.

**Primero preséntame el plan y espera mi "adelante"** (ver "Flujo de trabajo" en CLAUDE.md).

## Objetivo

Que un reclutador o un ingeniero que abra el repo entienda en **2 minutos** qué hace el proyecto,
qué tan bien funciona (con números medidos) y cómo está construido, y que en **10 minutos** pueda
correrlo. Esta fase es sobre todo documentación y pulido: **nada de funciones nuevas** fuera de
lo que se lista aquí.

Todo lo que se diga debe ser **verdad y verificable en el repo**: cada número sale de un reporte
o archivo de métricas que exista, con su liga. Nada de "production-ready at scale" ni frases de
marketing. Lo que no se probó se dice.

## 1. Arreglar `citas.recall` (pendiente de la fase 12)

El umbral de 85 % no se cumple (78 % en la última corrida) y la falla ya existía con `agente_v1`.

- Investiga la **causa raíz** en los casos que fallan (man-01, mix-03, mix-05, ing-01 y los que
  hayan fallado antes): ¿el agente no busca en el manual?, ¿busca pero responde sin el bloque de
  cita?, ¿la métrica es demasiado estricta con algo correcto? Muéstrame la evidencia antes de
  arreglar.
- Arregla la causa con el **cambio mínimo** (prompt, herramienta o métrica, lo que corresponda).
  **No bajes el umbral.** Si la métrica estaba mal, explica por qué y que el juez esté de acuerdo.
- Como es un problema de variación, mide con **repeticiones** (por ejemplo 3 corridas de los
  casos de citas, sin juez) antes y después, y reporta la tasa con su rango, no una sola corrida.
- Si al final una corrida completa de v1 cumple todos los umbrales, déjala como el reporte de
  referencia del README.

## 2. README

- **`README.md` en inglés** (es la versión que leen en EE. UU.) y **`README.es.md` en español**,
  con el mismo contenido y una liga entre ellos arriba.
- Estructura sugerida (ajústala si tienes una razón):
  1. Una línea de qué es + captura o GIF principal.
  2. **Qué problema resuelve** (técnico de planta, alarma, manual en inglés, historial).
  3. **Resultados medidos** en una tabla: evals (aciertos, citas, red team, falsas alarmas),
     RAG (recall@5 coloquial vs texto), v1 vs v2, ahorro de caching, modelo de riesgo contra
     líneas base con sus intervalos, costo por pregunta. Cada número con liga a su reporte.
  4. **Arquitectura**: un diagrama en Mermaid (se ve directo en GitHub) con API, agente, grafo,
     RAG, SQL de solo lectura, modelo de riesgo, MCP, webhooks, Postgres, interfaz y proxy.
  5. **Decisiones de ingeniería** (las 6-8 más interesantes, una o dos líneas cada una, con liga
     a la nota de fase): seguridad del SQL en 3 capas, human-in-the-loop, defensa contra prompt
     injection, juez calibrado, v1 elegido sobre v2 por medición, firma HMAC e idempotencia,
     carga segura del modelo, sin deploy público.
  6. **Cómo correrlo** en 10 minutos (desarrollo) y modo producción en local.
  7. **Mapa del repo** y liga a las notas de cada fase.
  8. **Limitaciones** (liga al documento de IA responsable).
  9. Stack y licencia.
- Quita el aviso de "en construcción".
- Capturas: reutiliza las de `docs/img/` y toma las que falten (página `/riesgo`, chat con bloque
  de riesgo), en formato `.webp` y sin datos sensibles. Comprueba que cada imagen del README se
  vea en GitHub.

## 3. IA responsable

`docs/ia-responsable.md` (y su versión en inglés `docs/responsible-ai.md`):

- **Qué hace y qué no hace** el asistente; para quién es y para quién no.
- **Límites conocidos**, con evidencia: errores que aún comete según las evals, variación de
  citas, datos simulados del modelo de riesgo, una sola planta de ejemplo, manuales generados.
- **Salvaguardas** y dónde están en el código: solo lectura, borradores con aprobación humana,
  topes de gasto, rate limit, revisión de salida, defensa contra inyección, no mandar más datos
  de los necesarios, API keys y candado.
- **Privacidad y datos**: qué se manda a Claude, qué se guarda, cuánto tiempo (retención) y qué
  no se debe subir.
- **Riesgos de seguridad física**: el asistente no sustituye procedimientos de bloqueo (LOTO), la
  inspección ni el criterio del técnico.
- **Qué haría falta para usarlo con una planta real**.

## 4. Video demo

- No lo grabas tú: escribe el **guion** en `docs/demo.md` para que yo lo grabe en **3 a 4
  minutos**: escenas en orden, qué pantalla abrir, qué escribir exactamente (preguntas ya
  probadas que respondan bien), qué decir en cada escena (en inglés, con versión en español) y
  cuánto dura cada una.
- Que cubra: pregunta con cita al manual, pregunta con SQL, borrador de orden y su aprobación,
  riesgo de falla, alarma por webhook que crea un borrador, métricas y evals, y el servidor MCP
  desde Claude Code.
- Incluye cómo dejar el ambiente listo antes de grabar (datos limpios, qué levantar) y cuánto
  costaría en API.
- En el README deja el lugar para la liga del video (la pongo yo después).

## 5. Pulido pequeño de la página `/riesgo`

Lo vi en la captura:

- En "Fuera de lo normal" aparece **"vibración 8 % abajo de su promedio"**. Eso no es una señal
  de riesgo: muestra solo desviaciones en la dirección que aumenta el riesgo y que pasen un mínimo
  razonable (propón el criterio). Aplica igual en la herramienta del agente, con su prueba.
- Las dos marcas verticales en las barras (umbrales medio y alto) no tienen leyenda: agrégala.
- La fecha de corte dice **30 nov 2026** y en la fase 12 se reportó **2026-11-26**: aclara cuál
  es la correcta y que coincida en la página, la herramienta, la API y la model card.

## 6. Cierre del plan

- `docs/00-plan-general.md`: fase 13 ✅ y una sección final **"Siguientes pasos"** con los
  pendientes reales (grafo v2 con riesgo, bases que no son la de ejemplo, deploy, extras del plan).
- `CLAUDE.md` "Estado actual" y `docs/prompts/README.md` actualizados.
- `docs/fase-13-portafolio.md`.
- Revisa que no quede nada desactualizado: ligas rotas en los `.md`, comandos que ya no
  existen, conteos de pruebas viejos, menciones a "en construcción".

## 7. Límites

- **Dependencias nuevas: ninguna.**
- **Tope de gasto de la API en toda la fase: $0.60.** Reporta el gasto con su desglose.
- Ningún INSERT/UPDATE/DELETE nuevo en el código de la app; si alguno es inevitable, avísame en
  el plan.

## 8. Al terminar

1. ruff, pytest y lo de `web/` en verde; CI en verde.
2. Resultado de `citas.recall` antes y después, con repeticiones, y el resultado de
   `scripts.evals.verificar`.
3. Commits pequeños y `git push` a `main`.
4. Resumen: archivos, gasto, **cada INSERT/UPDATE/DELETE agregado** y qué debo hacer yo (grabar el
   video, revisar el README en GitHub, etc.).
