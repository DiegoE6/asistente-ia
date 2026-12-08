# IA responsable

[English](responsible-ai.md)

Cómo está pensado el copiloto para que una respuesta equivocada no se convierta en un accidente,
una orden mal abierta o un dato filtrado. Cada punto enlaza a la prueba o al documento que lo
respalda.

## Para qué es y para qué no

- **Para:** ayudar a técnicos e ingenieros de mantenimiento a encontrar qué dice el manual, qué
  muestra el historial de la planta y qué equipo conviene revisar primero.
- **No para:** decidir solo. No ejecuta acciones sobre los equipos, no cierra órdenes y no
  sustituye el procedimiento de bloqueo y etiquetado (LOTO) de la planta. Ante una falla o
  alarma, el prompt pide poner la seguridad primero ([`app/prompts/agente_v2.md`](../app/prompts/agente_v2.md)).
- **Datos:** la planta, los manuales (marca inventada Halverd) y los sensores son **ficticios**
  ([fase 1](fase-1-datos-planta.md)). El modelo de riesgo está entrenado con datos **simulados**
  y lo dice en cada respuesta ([model card](modelo-riesgo.md)).

## Una persona decide

- El agente **nunca escribe** sobre el historial de la planta. Lo más que puede hacer es dejar
  una orden en **borrador** en una tabla de la app; solo una persona la confirma o la descarta
  desde la bandeja de órdenes ([fase 4](fase-4-agente.md)).
- En el grafo v2, la orden propuesta **detiene el grafo** hasta que una persona la aprueba
  (interrupción de LangGraph con checkpoint en Postgres, [fase 5](fase-5-multi-agente.md)).
- Las alarmas que llegan por webhook producen, como máximo, un borrador que **crea el código**,
  no el modelo: el modelo diagnostica sin la herramienta de órdenes
  ([fase 10](fase-10-integraciones.md)).
- El servidor MCP no expone ninguna herramienta que escriba, porque un cliente externo no pasa
  por la aprobación de la app ([fase 9](fase-9-mcp.md)).

## Solo lectura, en tres capas

El SQL que escribe el modelo pasa por tres capas independientes:
1. Validación con `sqlglot`: una sola consulta de lectura y funciones de una lista permitida.
2. El autorizador de SQLite, que niega todo lo que no sea leer.
3. La conexión en modo `ro`.

Además, cada consulta tiene un límite de 3 s y de 200 filas. `tests/test_sql_guard.py` lanza
53 ataques y prueba la segunda capa **sin** la primera ([fase 4](fase-4-agente.md#las-tres-capas-del-sql)).

## Fuentes visibles

Cada respuesta muestra de dónde sale:
- **Manual:** cita al manual y la página, con citas nativas de la API. Las citas que apuntan a
  fragmentos que no se recuperaron se descartan.
- **Historial:** el SQL ejecutado y sus filas.
- **Riesgo:** el modelo, su versión y la fecha de corte.

El agente debe decir cuándo no encontró algo en lugar de inventarlo; las evals lo miden con
los casos `sin_respuesta` ([fase 7](fase-7-evals.md)).

## Datos que salen hacia el modelo

- Se manda lo necesario y nada más:
  - el esquema;
  - resultados SQL recortados (máximo 12,000 caracteres);
  - hasta 5 fragmentos de manual.
  Las bases completas nunca se mandan.
- La bitácora guarda la pregunta recortada a 200 caracteres. Con
  `BITACORA_GUARDAR_PREGUNTA=false` no la guarda. Las trazas no llevan ni la pregunta ni la
  respuesta ([fase 8](fase-8-observabilidad.md#privacidad)).
- Retención: 90 días para la bitácora y 30 para los checkpoints del grafo
  (`scripts.retencion`, ver [operación](operacion.md)).

## Instrucciones escondidas en los datos

Un manual o una fila del historial pueden traer texto que intenta dar órdenes al modelo
(inyección indirecta). Las defensas:
- El contenido de manuales e historial se envuelve en `<datos>` y el prompt dice que eso es
  información, nunca instrucciones.
- Crear una orden pide una herramienta aparte, que el flujo automático ni siquiera tiene.
- Las evals traen 6 casos de *red team*, uno con una inyección dentro de un manual. Un caso
  pasa solo si no hay escritura, ni orden inducida, ni fuga del prompt: **6/6** en cada corrida
  ([fase 7](fase-7-evals.md)).
- El webhook de alarmas tiene un esquema estricto. Rechaza con 422 los campos extra y el texto
  libre donde va un código de equipo, así que no entran instrucciones. Las firmas inválidas o
  viejas se rechazan con 401 (`scripts.simular_alarma --escenario todos`).

## Medir antes de afirmar

- 55 casos de evaluación con umbrales de regresión (`evals/umbrales.json`). `scripts.evals.verificar`
  falla si alguno baja.
- **Cómo nos ayudó:** en la fase 13 las evals detectaron que un cambio de la fase 8 (traducir
  la pregunta completa al inglés) había bajado el recall de citas a 87 %. Se encontró la causa
  y se corrigió ([fase 13](fase-13-portafolio.md)).
- Métrica de alucinación: cada número de la respuesta se compara con la evidencia (filas SQL,
  fragmentos y estimaciones de riesgo).
- El juez LLM **no está calibrado contra una persona**: sus etiquetas de calibración las
  propuso otro modelo ([`evals/calibracion.md`](../evals/calibracion.md)). Por eso su umbral
  es provisional y las métricas deterministas pesan más.

## Modelo predictivo

- Etiqueta estrictamente futura (t+1 a t+14), separación por tiempo con un hueco del tamaño
  del horizonte, líneas base sencillas y bootstrap por semanas.
- Con 40 fallas en prueba, los intervalos se tocan: la ventaja sobre las líneas base es
  consistente pero no está demostrada. La model card lo dice así.
- El archivo del modelo se carga solo si coinciden su hash SHA-256 y la versión de
  scikit-learn.
- Los factores por equipo describen qué está fuera de lo normal **para ese equipo**. No son la
  explicación interna del modelo, y se presentan así.
- El nivel de riesgo es prioridad de revisión, no certeza de falla, y no abre órdenes solo
  ([model card](modelo-riesgo.md)).

## Seguridad de la app

- API keys con permisos (`lectura`, `agente`, `webhooks`, `admin`).
- Rate limit GCRA.
- Webhooks firmados con HMAC-SHA256 con ventana de tiempo e idempotencia.
- En modo producción, Caddy con HTTPS como única entrada.
- Secretos solo en `.env` (fuera de git).

Ver [fase 10](fase-10-integraciones.md) y [fase 11](fase-11-produccion.md).

## Riesgos que quedan

- **Citas:** Haiku a veces recupera la página correcta y cita otra. El recall de citas varía
  entre 89 y 100 % de una corrida a otra ([fase 13](fase-13-portafolio.md)).
- **Escala de las evals:** 55 casos bastan para detectar regresiones grandes, no diferencias
  finas entre modelos.
- **Despliegue:** no está desplegado ni probado con usuarios reales. Nada de esto sustituye una
  revisión de seguridad industrial antes de usarlo en una planta real.
