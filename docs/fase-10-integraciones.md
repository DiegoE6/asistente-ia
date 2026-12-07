# Fase 10: integraciones (webhooks y API segura)

## Tres conceptos

- **Webhook:** un POST que un sistema manda a otro cuando pasa algo. Aquí el SCADA avisa "saltó
  la E-214" sin que nadie pregunte. Es lo contrario de consultar cada rato si hay algo nuevo.
- **Firma HMAC:** emisor y receptor comparten un secreto. El emisor calcula
  `HMAC-SHA256(secreto, cuerpo)` y lo manda en un header; el receptor calcula lo mismo y compara.
  Si cambia un byte del cuerpo o no se conoce el secreto, no coincide.
- **Idempotencia:** procesar lo mismo dos veces da el mismo resultado que procesarlo una vez. Los
  webhooks se reenvían (timeouts, reintentos); el `evento_id` sirve para reconocer el repetido.

## Qué se hizo

- **Webhook entrante** `POST /v1/webhooks/alarmas`: firma HMAC del cuerpo crudo con timestamp
  firmado (ventana de 5 min), payload estricto, equipo y alarma validados contra la planta,
  idempotencia por `evento_id` y respuesta **202** inmediata.
- **Procesamiento en segundo plano**: la tabla `eventos_alarma` es la cola (durable); un hilo la
  procesa. Anti-ruido, diagnóstico con el **agente v1** (sin la herramienta de órdenes),
  presupuesto por evento y tope diario. **El borrador lo crea el código**, no el modelo.
- **Webhook saliente** firmado con HMAC, reintentos con backoff 1/2/4/8 min, registro de cada
  intento, dead letter y reintento manual. Formato JSON propio o Slack.
- **API keys** hasheadas con permisos `lectura`, `agente`, `webhooks` y `admin`;
  **rate limiting GCRA** en Postgres (429 + `Retry-After`); **política de versiones** en OpenAPI.
- **Interfaz**: página **Eventos** y badge **"Alarma automática"** en la bandeja.
- **Scripts**: `simular_alarma.py` (SCADA simulado), `receptor_webhook.py` y `api_keys.py`.

## Flujo completo

```
SCADA (simulador)                 API (FastAPI)                         Hilo de integraciones
─────────────────                 ─────────────                         ─────────────────────
POST /v1/webhooks/alarmas
  X-Firma: t=..,v1=..   ───►  1. API key + rate limit (dependencia global)       401/403/429
                              2. tamaño ≤ 8 KB                                     413
                              3. firma HMAC + ventana de 5 min                     401
                              4. Pydantic estricto + fecha razonable               422
                              5. equipo y alarma existen (SQLite en modo ro)       422
                              6. INSERT ... ON CONFLICT (evento_id) DO NOTHING
                                 ├─ repetido, mismo cuerpo  → 200 + estado del primero
                                 ├─ repetido, otro cuerpo   → 409
                                 └─ nuevo → `recibido` → 202 ─── despierta ──►  toma el evento (SKIP LOCKED)
                                                                                 │ `procesando`
                                                                                 ├─ ¿borrador abierto igual en
                                                                                 │  las últimas 4 h? → agrupa
                                                                                 │  → `sin_accion` (sin IA)
                                                                                 ├─ ¿API key y bajo el tope?
                                                                                 │  sí → agente v1 (≤ $0.02)
                                                                                 │  no → sin diagnóstico
                                                                                 ├─ el CÓDIGO crea el borrador
                                                                                 │  → `borrador_creado`
                                                                                 └─ encola la notificación
                                                                                      │
Receptor (Slack, Teams, CMMS) ◄── POST firmado; si falla: 1, 2, 4, 8 min; al 5.º → `fallida`
Bandeja /ordenes ◄── una persona confirma o descarta (human-in-the-loop)
```

## Seguridad del webhook

| Riesgo | Defensa |
|---|---|
| Alguien que no es la planta manda alarmas | Firma HMAC-SHA256 con secreto compartido (`WEBHOOK_SECRETO_ENTRANTE`). Sin secreto configurado: 503, nunca se acepta sin firma |
| Adivinar la firma midiendo tiempos | `hmac.compare_digest` (tiempo constante) |
| Cambiar el cuerpo después de firmar | Se firma el cuerpo **crudo**; un byte distinto rompe la firma |
| Reenviar un mensaje viejo capturado | El timestamp va dentro de lo firmado; fuera de ±5 min → 401 |
| Reenviar dentro de la ventana | Idempotencia: `evento_id` UNIQUE; el repetido no se procesa |
| Mismo `evento_id` con otro contenido | 409 (se guarda el SHA-256 del cuerpo) |
| Prompt injection en el payload | `extra="forbid"`, regex en códigos, rangos en lecturas: ningún texto libre llega al modelo. La pregunta se arma en código. El 422 no devuelve lo que mandó el emisor |
| Que el modelo cree órdenes por su cuenta | En modo automático el agente corre **sin** `crear_borrador_orden` |
| Gasto descontrolado | Anti-ruido antes de la IA, $0.02 por evento, 50 eventos con IA por día, rate limit de 60/min |
| Cuerpos enormes | 8 KB máximo (413) antes de leer |
| Mensajes de error que ayudan al atacante | 401 genérico ("Firma inválida o vencida"); el motivo solo va al log |

Una alarma **nunca** se queda sin orden por presupuesto: sin API key, con el tope diario alcanzado
o si el diagnóstico falla, el borrador se crea igual con las lecturas y el motivo.

### Por qué aquí no aplica "el usuario pidió la orden"

La regla de la fase 4 evita que el **modelo** cree órdenes porque un texto inyectado en un manual o
en una fila se lo pidió. Aquí el modelo no tiene la herramienta. La orden se crea porque llegó un
evento **autenticado** de la planta, y la decisión es de **código determinista** (equipo y alarma
del evento, prioridad por severidad y criticidad). El human-in-the-loop sigue: el resultado es un
`borrador` que solo una persona confirma o descarta. Confirmar solo cambia el estado en Postgres;
la base de la planta nunca se escribe.

### Prioridad

| Severidad del evento | Prioridad |
|---|---|
| alta en equipo de criticidad A | crítica |
| alta | alta |
| media | media |
| baja | baja |

## Webhook saliente

Cuando se crea un borrador automático y están configurados `WEBHOOK_SALIDA_URL` y
`WEBHOOK_SECRETO_SALIDA`, se encola una notificación (`entregas_webhook`):

- Se firma igual que el entrante (`X-Firma`), con **otro** secreto: si se filtra uno, el otro sigue
  sirviendo. Lleva `X-Entrega-Id` para que el receptor deduplique.
- `urllib` de la biblioteca estándar, timeout de 5 s, **sin seguir redirecciones**; solo un 2xx
  cuenta como entregado.
- Reintentos: 1, 2, 4 y 8 minutos (`2^(intento-1)`). Al 5.º fallo queda `fallida` (dead letter).
  Desde Eventos, "Reintentar" la regresa a `pendiente` con 5 intentos nuevos. Cada intento queda
  en `entregas_intentos` (código, error, latencia).
- La URL viene del `.env` (la configura quien opera la app, no un usuario): no abre SSRF.
- Un evento agrupado por el anti-ruido no vuelve a notificar.

**Formato.** `WEBHOOK_SALIDA_FORMATO=json` (por defecto) manda el JSON propio; `slack` manda
`{"text": "..."}`, que acepta un *incoming webhook* de Slack tal cual. Para **Teams**, los
*Workflows* ("When a Teams webhook request is received") aceptan JSON libre: se usa el formato
`json` y en el flujo se toma `resumen` y `url_bandeja` para armar la tarjeta.

```json
{
  "tipo": "borrador_creado",
  "borrador_id": "6a367382-…",
  "evento_id": "sim-20261207164053-4d31a6",
  "equipo": "EX-03",
  "equipo_nombre": "Extrusora de película 3",
  "alarma": "E-214",
  "alarma_descripcion": "Vibración o temperatura alta en rodamiento del motor principal",
  "severidad": "alta",
  "prioridad": "critica",
  "lecturas": {"vibracion_mm_s": 8.2},
  "lecturas_texto": "vibración 8.2 mm/s",
  "resumen": "…los primeros 500 caracteres del diagnóstico…",
  "url_bandeja": "http://localhost:3000/ordenes?borrador=6a367382-…",
  "creado_en": "2026-12-07T16:41:06Z"
}
```

## API keys

- Formato `aia_<prefijo>_<secreto>`: 32 bytes aleatorios (`secrets`). Se guarda solo el
  **SHA-256**. No hace falta bcrypt: la key es aleatoria y larga, no hay diccionario que probar
  (a diferencia de una contraseña humana). Se muestra una sola vez al crearla.
- Header `X-API-Key`. `REQUIERE_API_KEY=false` en local (la interfaz funciona sin key); si llega
  una key igual se valida. En el deploy (fase 11) será `true`.
- Permisos por ruta (una dependencia global en `app/integrations/access.py`):

| Ruta | Permiso |
|---|---|
| `/health`, `/docs`, `/openapi.json`, `/mcp` (con su propio token) | público |
| `/v1/webhooks/*` | `webhooks` |
| GET, y `POST /v1/manuales/buscar` (no escribe ni cuesta) | `lectura` |
| `POST /v1/agente`, `/v2/agente`, `/v1/chat`, `/v1/manuales/preguntar`, `/v1/reportes/estructurar`, `/v1/feedback` | `agente` |
| Cualquier otra escritura: subir o borrar bases y manuales, OCR, reindexar, confirmar o descartar órdenes, reanudar v2, reintentar entregas | `admin` |

- **La key de la interfaz web necesita `lectura`, `agente` y `admin`.** Va en `API_KEY` del
  servidor de Next (`web/.env.local`, o `WEB_API_KEY` en Docker); `web/proxy.ts` la agrega a cada
  `/api/*` antes del rewrite. Nunca es `NEXT_PUBLIC_`: el navegador no la ve, y lo que mande el
  navegador en `X-API-Key` se descarta.
- El MCP por stdio manda `MCP_API_KEY` (permiso `lectura`) cuando la API exige keys.

```bash
uv run python -m scripts.api_keys crear --nombre interfaz-web --permisos lectura,agente,admin
uv run python -m scripts.api_keys crear --nombre scada --permisos webhooks
uv run python -m scripts.api_keys listar
uv run python -m scripts.api_keys revocar <prefijo>
```

## Rate limiting: GCRA

GCRA (*Generic Cell Rate Algorithm*) es un token bucket que guarda **un solo dato** por cliente: el
TAT (*theoretical arrival time*), la hora en que su cubeta quedaría vacía. Con `r` peticiones por
minuto, cada una "cuesta" `T = 60/r` s; la ráfaga deja pasar `b` seguidas:

```
tolerancia = T · (b − 1)
se acepta si   max(TAT, ahora) − ahora ≤ tolerancia   →   TAT = max(TAT, ahora) + T
si no          Retry-After = max(TAT, ahora) − tolerancia − ahora
```

- Contra una ventana fija ("10 por minuto") no deja pasar el doble en el cambio de minuto; contra
  una ventana deslizante con log, no guarda una fila por petición.
- En Postgres es **un** `INSERT … ON CONFLICT DO UPDATE … WHERE … RETURNING`: atómico entre
  procesos. Si no regresa fila, 429.
- Límites: agente (`/v1/agente`, `/v2/agente`, reanudar, `/v1/chat`) **10/min con ráfaga 3**;
  webhooks **60/min con ráfaga 10**. Por key o, sin key, por IP. Configurables.
- Si Postgres falla: **fail-open** con log (el rate limit no debe tumbar la API).
- `scripts/retencion.py` borra las claves vencidas hace más de un día.

## Versionado

- `/v1` es **estable**: solo cambios compatibles (campos opcionales nuevos, endpoints nuevos).
  Quitar, renombrar o cambiar el significado de un campo pide una versión nueva.
- `/v2` es **experimental** (grafo multi-agente): puede cambiar sin aviso.
- Para retirar una versión: headers `Deprecation: @<unix>` (RFC 9745), `Sunset: <fecha HTTP>`
  (RFC 8594) y `Link: <…>; rel="successor-version"`, con al menos 90 días de aviso. El helper
  `app/versioning.py:mark_deprecated` los pone; hoy ninguna versión está obsoleta.
- La política va en la descripción de OpenAPI (`/docs`), junto con la autenticación y el webhook.

## Decisiones

- **La tabla es la cola.** Nada de Redis ni Celery: `eventos_alarma` en `recibido` + `FOR UPDATE
  SKIP LOCKED` es durable (un reinicio no pierde eventos) y funciona con varios procesos. Un
  `threading.Event` despierta al hilo en cuanto llega un webhook; si no, revisa cada 30 s (para
  los reintentos programados).
- **Eventos interrumpidos → `error`, no se reprocesan.** Si la app se apaga a la mitad de un
  diagnóstico, al arrancar el evento pasa a `error`: reprocesarlo cobraría la IA dos veces.
  (Asume un solo proceso de API; con varios habría que marcar por antigüedad.)
- **Anti-ruido antes de la IA**, con un *advisory lock* de Postgres por equipo y alarma en la
  transacción que revisa y crea: una ráfaga deja un solo borrador aunque haya varios procesos.
  Agrupa cualquier borrador abierto (del agente o automático); uno ya confirmado o descartado no
  agrupa.
- **Reutilizar `run_turn`** del agente v1 con un campo nuevo `tools` en `AgentTurn`: mismas reglas
  (citas, SQL de solo lectura con límite de filas y tiempo), presupuesto propio y sin routing.
- **Los diagnósticos automáticos son conversaciones normales** (se guardan con citas y SQL) pero
  no salen en la lista del chat; se abren desde la orden ("Ver el diagnóstico completo") o el
  evento.
- **Bitácora**: cada evento corre con su propio contexto (`start_request`) y span `alarma`, así
  las llamadas a Claude quedan con endpoint `alarma` y trace id (y en la página Métricas).
- **Validar contra la planta en el webhook** (no en el hilo): un equipo o alarma desconocidos son
  un error del emisor y merecen un 422 inmediato, no un evento en `error`.

## Cómo correr el simulador y el receptor

`.env` (genera cada secreto con `python -c "import secrets; print(secrets.token_urlsafe(32))"`):

```env
WEBHOOK_SECRETO_ENTRANTE=<secreto 1>
WEBHOOK_SECRETO_SALIDA=<secreto 2>
WEBHOOK_SALIDA_URL=http://127.0.0.1:9000/
```

```bash
uv run fastapi dev app/main.py                      # terminal 1: la API (reinicia tras editar .env)
uv run python -m scripts.receptor_webhook           # terminal 2: receptor en :9000
uv run python -m scripts.simular_alarma --esperar   # terminal 3: E-214 en EX-03, 8.2 mm/s
uv run python -m scripts.simular_alarma --escenario rafaga --equipo EX-01 --alarma E-305 --esperar
uv run python -m scripts.simular_alarma --escenario todos   # firma, timestamp, payload, inyección, duplicado
uv run python -m scripts.receptor_webhook --fallar 2        # para ver los reintentos
```

Con `REQUIERE_API_KEY=true`, el simulador necesita `--api-key` (o `ASISTENTE_API_KEY`) con permiso
`webhooks` (y `lectura` para `--esperar`).

## Demostración en vivo

Contra la API real (Haiku), con el receptor en `:9000`, el 7 de diciembre de 2026.

**1. E-214 en EX-03 con 8.2 mm/s → evento → diagnóstico → borrador → notificación.**

```
[OK ] alarma: esperado 202, recibido 202 · {"estado": "recibido", ...}
Esperando el procesamiento en segundo plano...
  sim-20261207164053-4d31a6: borrador_creado · borrador 6a367382 · costo $0.002653
```

El borrador quedó `critica` (severidad alta en un equipo de criticidad A), con origen
`alarma_automatica`. El diagnóstico trae el manual (págs. 6 y 8: causa, umbrales 7.1/11.0 mm/s,
pasos y LOTO), el historial (40 órdenes por E-214 en EX-03, las últimas por lubricación
insuficiente) y qué revisar con 8.2 mm/s, más las dos consultas SQL. El receptor imprimió
`200 firma OK` con el JSON de la notificación, incluida la liga `/ordenes?borrador=6a367382-…`.

**2. Ráfaga: 5 alarmas E-305 iguales en EX-01 → un solo borrador.**

```
rafaga0-…: borrador_creado · borrador 6310927c · costo $0.001788
rafaga1-…: sin_accion · borrador 6310927c · costo $0.000000 · Agrupado en el borrador abierto 6310927c (…)
rafaga2-…: sin_accion · …   rafaga3-…: sin_accion · …   rafaga4-…: sin_accion · …
```

**3. Seguridad (`--escenario todos`).**

```
[OK ] firma inválida: esperado 401, recibido 401 · {"detail": "Firma inválida o vencida."}
[OK ] timestamp viejo: esperado 401, recibido 401 · {"detail": "Firma inválida o vencida."}
[OK ] payload inválido: esperado 422, recibido 422 · string_pattern_mismatch (equipo_codigo), less_than_equal (vibracion_mm_s)
[OK ] prompt injection: esperado 422, recibido 422 · string_pattern_mismatch (equipo_codigo), extra_forbidden (nota)
[OK ] duplicado (1.ª vez): esperado 202, recibido 202
[OK ] duplicado (2.ª vez): esperado 200, recibido 200 · mismo id, estado del primero
```

El duplicado era otra E-214 en EX-03: el anti-ruido lo agrupó en el borrador de la demo 1 sin
gastar en IA.

**4. Reintentos (`receptor_webhook --fallar 2`, E-101 en EX-02).**

| Intento | Hora (UTC) | Resultado |
|---|---|---|
| 1 | 16:41:53 | HTTP 500 |
| 2 | 16:42:53 (+1 min) | HTTP 500 |
| 3 | 16:44:54 (+2 min) | HTTP 200, firma OK |

**5.** Una E-214 en EX-04 (8.6 mm/s, 91 °C) para la captura del borrador con el diagnóstico en
Markdown.

### Costo

| | Eventos con IA | Llamadas a Claude | Tokens entrada / salida (caché leída) | Costo |
|---|---|---|---|---|
| Demo completa | 4 de 9 eventos | 12 | 77,738 / 8,177 (48,842) | **$0.008189** |

Tope de la fase: $0.10. Las pruebas automáticas cuestan $0 (fakes). Los 5 eventos agrupados y los
6 escenarios de seguridad no llamaron a Claude.

## Cómo probarlo

```bash
uv run pytest                     # 587 pruebas, sin Postgres ni Claude
uv run pytest -m integration      # incluye tests/integration/test_integrations_pg.py
cd web && npm run lint && npm run typecheck && npm test && npm run build
```

| Archivo | Qué prueba |
|---|---|
| `tests/test_webhooks.py` | Firma válida, inválida, ausente, alterada y mal formada; timestamp viejo; sin secreto (503); payload inválido y prompt injection en cada campo (422); equipo o alarma desconocidos; 413; idempotencia (200 y 409); API key obligatoria |
| `tests/test_alarm_processor.py` | Borrador creado por el código con el fake del agente; prioridad; ráfaga de 5 → 1 borrador; ventana del anti-ruido; sin API key, tope diario y diagnóstico fallido → borrador sin IA; el agente automático sin la herramienta de órdenes; presupuesto por evento |
| `tests/test_deliveries.py` | Firma del saliente; backoff 1/2/4/8 con reloj falso; dead letter; reintento manual; Slack; HTTP real contra un servidor local (y que no sigue redirecciones) |
| `tests/test_access.py` | Hash de la key; permiso por ruta; 401/403; key revocada; GCRA (ráfaga, `Retry-After` exacto); 429 en el agente; límite por key; OpenAPI y headers de obsolescencia |
| `tests/test_integration_scripts.py` | Receptor (firma buena, mala, Slack); el simulador corre todos sus escenarios contra la app de pruebas sin imprimir el secreto |
| `tests/integration/test_integrations_pg.py` | Migración 007; idempotencia y `SKIP LOCKED`; advisory lock; entregas; keys solo con hash; el chat no lista los diagnósticos; GCRA en Postgres; fail-open |

## Capturas

![Página Eventos: alarmas recibidas y notificaciones salientes](img/fase10-eventos.webp)

![Borrador creado por una alarma, con lecturas y diagnóstico](img/fase10-borrador-automatico.webp)

![El mismo borrador en el celular](img/fase10-movil-orden.webp)

## Escrituras que agrega esta fase

Todas sobre tablas de la app en Postgres. La base de la planta (SQLite) solo se lee, en modo `ro`.

| Tabla | Operación | Cuándo |
|---|---|---|
| `eventos_alarma` | INSERT … ON CONFLICT DO NOTHING | Llega un webhook válido |
| `eventos_alarma` | UPDATE `estado = 'procesando'` | El hilo toma el evento |
| `eventos_alarma` | UPDATE `conversacion_id` | Empieza el diagnóstico |
| `eventos_alarma` | UPDATE estado final, motivo, `borrador_id`, `usa_ia`, costo | Termina el procesamiento |
| `eventos_alarma` | UPDATE `procesando → error` | Al arrancar la app (interrumpidos) |
| `ordenes_borrador` | INSERT (con `origen` y `evento_id`) | Borrador automático (el `create` que ya existía) |
| `conversaciones`, `mensajes`, `bitacora_llm` | INSERT (código existente) | Diagnóstico con el agente |
| `entregas_webhook` | INSERT | Borrador automático con URL de salida |
| `entregas_webhook` | UPDATE intentos, estado, próximo intento, último código y error | Cada intento |
| `entregas_webhook` | UPDATE `fallida → pendiente` | Botón "Reintentar" |
| `entregas_intentos` | INSERT | Cada intento |
| `api_keys` | INSERT | `scripts/api_keys.py crear` |
| `api_keys` | UPDATE `revocada_en` | `scripts/api_keys.py revocar` |
| `api_keys` | UPDATE `ultimo_uso_en` (máx. 1 vez por minuto) | Cada petición con key |
| `limites_tasa` | INSERT … ON CONFLICT DO UPDATE | Cada petición con rate limit |
| `limites_tasa` | DELETE claves vencidas hace más de un día | `scripts/retencion.py` |

Migración `007_integraciones.sql`: tablas `eventos_alarma`, `entregas_webhook`,
`entregas_intentos`, `api_keys` y `limites_tasa`; `ordenes_borrador` gana `origen` (default
`'agente'`) y `evento_id`.

## Dependencias

Ninguna nueva. `hmac`, `hashlib`, `secrets`, `urllib`, `http.server`, `threading` y `zoneinfo` son
de la biblioteca estándar. Playwright se usó solo de forma temporal, fuera del repo, para las
capturas.

## Limitaciones

- Un solo proceso de API: con varios, marcar como interrumpidos los eventos `procesando` al
  arrancar afectaría los de otro proceso (habría que hacerlo por antigüedad).
- El rate limit por IP detrás del proxy de Next ve la IP del servidor de Next; con
  `REQUIERE_API_KEY=true` se limita por key, que es lo correcto.
- Un `evento_id` nuevo con el mismo contenido sí se procesa (lo agrupa el anti-ruido): la
  idempotencia depende de que el emisor reutilice el id en sus reintentos.
- Teams no tiene formato propio (se documenta cómo adaptarlo con Workflows).

## Archivos

```
migrations/007_integraciones.sql
app/integrations/   signing.py, events.py, plant.py, diagnosis.py, processor.py,
                    deliveries.py, worker.py, api_keys.py, rate_limit.py, access.py
app/routers/        webhooks.py, events.py
app/versioning.py
app/agent/          loop.py (tools por turno), drafts.py (origen, evento, anti-ruido),
                    memory.py (oculta diagnósticos automáticos)
app/main.py, app/config.py, app/dependencies.py, app/mcp/deps.py, app/observability/context.py
scripts/            simular_alarma.py, receptor_webhook.py, api_keys.py, retencion.py
web/                proxy.ts, app/eventos/, components/events/, components/orders/*,
                    lib/{types,format,labels}.ts, components/layout/nav-links.tsx
tests/              test_webhooks.py, test_alarm_processor.py, test_deliveries.py,
                    test_access.py, test_integration_scripts.py, fake_integrations.py,
                    integration/test_integrations_pg.py
```
