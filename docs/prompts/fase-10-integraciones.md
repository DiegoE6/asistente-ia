# Fase 10 — Integraciones: webhooks y API segura

Lee antes: `CLAUDE.md`, `docs/00-plan-general.md` y las notas de las fases 4, 5, 8 y 9.

**Primero preséntame el plan y espera mi "adelante"** (ver "Flujo de trabajo" en CLAUDE.md).

## Objetivo

Que el copiloto **reaccione solo a eventos de la planta**, no solo a preguntas: cuando el sistema
de la planta (SCADA/PLC, simulado) dispara una alarma, manda un **webhook**; el copiloto diagnostica
con manual e historial y deja una **orden en borrador** para que una persona la confirme, y avisa
por un **webhook saliente**. Además, la API queda lista para integrarse con otros sistemas: API
keys, rate limiting y versionado.

Explícame en 2-3 líneas qué es un webhook, qué es una firma HMAC y qué es idempotencia.

## 1. Webhook entrante de alarmas

- `POST /v1/webhooks/alarmas`. Payload validado con Pydantic: `evento_id`, `equipo_codigo`,
  `codigo_alarma`, `ocurrio_en`, `severidad` y lecturas opcionales (`vibracion_mm_s`,
  `temperatura_c`, ...). Formatos estrictos (regex de códigos, rangos numéricos); nada de texto
  libre que llegue al modelo.
- **Firma HMAC-SHA256** del cuerpo crudo con un secreto compartido (`WEBHOOK_SECRETO_ENTRANTE` en
  `.env`), en un header, comparada en tiempo constante. Sin firma válida → 401.
- **Protección contra reenvíos**: timestamp firmado y ventana de 5 minutos.
- **Idempotencia**: el mismo `evento_id` dos veces se procesa una sola vez (tabla de eventos con
  `evento_id` único); la segunda vez responde 200 con el estado del primero.
- **Responde rápido (202)** y procesa en segundo plano (cola + hilo, como la bitácora de la fase
  8, o lo que justifiques). Estados del evento: recibido → procesando → borrador_creado / sin_accion
  / error.

## 2. Qué hace el copiloto con la alarma

- Corre el agente **v1** (el recomendado) en modo automático con una pregunta armada **en código**
  a partir de los campos validados (equipo, alarma, lecturas), no con texto del payload.
- El diagnóstico usa manual e historial con las mismas reglas (citas, SQL de solo lectura).
- **El borrador lo crea el código, no el modelo**: con el equipo y la alarma del evento, prioridad
  según severidad, y la justificación tomada del diagnóstico. Queda en estado `borrador` con
  origen `alarma_automatica` y la liga al evento: una persona lo confirma en la bandeja. Explica
  por qué aquí no aplica la regla de "el usuario pidió la orden" y cómo se mantiene el
  human-in-the-loop.
- **Anti-ruido**: si ya hay un borrador abierto para el mismo equipo y alarma en las últimas N
  horas (configurable), no se crea otro; se agrega el evento al existente.
- Presupuesto de costo por evento (configurable) y tope diario de eventos procesados con IA.

## 3. Webhook saliente de notificación

- Cuando se crea un borrador automático, se manda un POST a `WEBHOOK_SALIDA_URL` (si está
  configurada) con el resumen y la liga a la bandeja, **firmado con HMAC** igual que el entrante.
- **Reintentos con backoff exponencial** (por ejemplo 1, 2, 4, 8 min, máx. 5) y registro de cada
  entrega (código, intento, error). Las que se agoten quedan como fallidas (dead letter) y se
  pueden reintentar desde la interfaz.
- Formato compatible con un "incoming webhook" de Slack o Teams además del JSON propio, si es
  sencillo; si no, solo JSON y documenta cómo adaptarlo.

## 4. Simulador de la planta

- `scripts/simular_alarma.py`: firma y manda eventos (por ejemplo E-214 en EX-03 con vibración
  8.2 mm/s), y escenarios de prueba: evento duplicado, firma inválida, timestamp viejo, payload
  inválido y una ráfaga de 5 alarmas iguales (debe crear un solo borrador).
- `scripts/receptor_webhook.py`: un receptor local mínimo que verifica la firma del webhook
  saliente e imprime lo que llega, para la demostración.

## 5. API keys, rate limiting y versionado

- **API keys** para integraciones externas: tabla con la key **hasheada** (nunca en claro), nombre,
  permisos (`lectura`, `agente`, `webhooks`), creada, último uso y revocada. Script para crear
  (muestra la key una sola vez) y revocar. Header `X-API-Key`.
- Configurable `REQUIERE_API_KEY` (default `false` en local para no romper la interfaz; en el
  deploy de la fase 11 será `true`). Si está encendido, la interfaz de Next manda su key desde el
  servidor (variable de entorno del lado servidor, nunca `NEXT_PUBLIC_`).
- **Rate limiting** en los endpoints caros (`/v1/agente`, `/v2/agente`, webhooks): por key o IP,
  guardado en Postgres (no en memoria del proceso), con `429` y `Retry-After`. Explica el
  algoritmo que elijas.
- **Versionado**: documenta la política (`/v1` estable, `/v2` experimental, cómo se marcaría una
  versión obsoleta con headers `Deprecation`/`Sunset`) y agrégalo a la descripción de OpenAPI.

## 6. Interfaz

- En la bandeja de órdenes: badge "Alarma automática" con las lecturas del evento y el diagnóstico.
- Página **Eventos**: eventos recibidos con su estado, y entregas del webhook saliente con su
  intento y error, con botón para reintentar las fallidas.

## 7. Pruebas ($0)

- Firma válida, inválida y ausente; timestamp viejo; payload inválido; idempotencia; anti-ruido.
- El borrador automático se crea con el fake del agente; presupuesto y tope diario.
- Webhook saliente: firma, reintentos con backoff (con reloj falso) y dead letter.
- API keys (hash, permisos, revocada) y rate limiting (429 con `Retry-After`).
- Payloads con intento de prompt injection en campos que no deberían tener texto → rechazados.
- Frontend: lint, typecheck, test y build.

## 8. Dependencias permitidas

Ninguna nueva si se puede con la biblioteca estándar (`hmac`, `hashlib`, `secrets`) y lo que ya
está instalado. Si necesitas alguna, justifícala.

## 9. Al terminar

1. ruff, pytest y lo de `web/` en verde; CI en verde.
2. **Demostración en vivo** con el simulador y el receptor: una alarma E-214 en la EX-03 → evento →
   diagnóstico → borrador en la bandeja → notificación recibida y verificada. Más la ráfaga (un
   solo borrador) y una firma inválida (401). Reporta el costo (tope de la fase: **$0.10**).
3. Captura de la página Eventos y del borrador automático en `docs/img/`.
4. `docs/fase-10-integraciones.md`: qué se hizo, el flujo completo (diagrama), seguridad del
   webhook, cómo correr el simulador y el receptor, y la política de versionado.
5. Plan general, "Estado actual" de `CLAUDE.md` y `docs/prompts/README.md` actualizados.
6. Commits pequeños y `git push` a `main`.
7. Resumen: archivos, dependencias, **cada INSERT/UPDATE/DELETE agregado**, costo y qué debo
   probar yo.
