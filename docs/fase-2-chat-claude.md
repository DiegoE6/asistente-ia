# Fase 2 — Chat con Claude

## Qué se hizo

La app ya habla con Claude. Esta fase todavía no usa los manuales ni la base de la planta
para responder (eso es la fase 3 con RAG y la 4 con herramientas). Lo que agrega:

1. **`POST /v1/chat`**: chat de mantenimiento que contesta en streaming (Server-Sent Events).
2. **`POST /v1/reportes/estructurar`**: convierte un reporte de falla escrito a mano en datos
   validados: equipo, alarma, síntomas, severidad, categoría y si requiere paro.
3. **`POST /v1/manuales/{id}/ocr`**: transcribe con la visión de Claude las páginas escaneadas
   que la fase 1 marcó con `requiere_ocr`.
4. **`/health`** ahora dice si la IA está configurada (`"ia": "configurada"` o `"sin clave"`).

Piezas:

```
app/
  llm/
    client.py     crea el cliente de Anthropic (timeout, reintentos); 503 si no hay clave
    errors.py     traduce los errores de la API a respuestas en español
    costs.py      tokens y costo en USD de cada llamada (se registran en el log)
    prompts.py    carga los prompts versionados de app/prompts/
    chat.py       validación del historial, stream y eventos SSE
    reports.py    reporte de falla con salida estructurada, reintento y advertencias
  prompts/        mantenimiento_v1.md, reporte_falla_v1.md, ocr_v1.md
  manuals/ocr.py  página PDF -> PNG -> Claude -> texto guardado
  routers/        chat.py, reports.py y el endpoint de OCR en manuals.py
migrations/002_origen_texto.sql
tests/
  fake_llm.py     cliente de Anthropic falso: ninguna prueba normal llama a la API
  live/           3 pruebas contra la API real (solo con `uv run pytest -m live`)
```

Cada respuesta trae `prompt_version` y `uso`:

```json
"uso": {"modelo": "claude-haiku-5-5", "tokens_entrada": 1408, "tokens_salida": 145, "costo_usd": 0.000213}
```

## Conceptos nuevos

- **Server-Sent Events (SSE)**: una respuesta HTTP que se queda abierta y manda eventos
  (`event: texto` + `data: {...}`) conforme Claude escribe. El técnico empieza a leer en un
  segundo. Es más simple que WebSockets porque solo va del servidor al cliente.
- **Salida estructurada (structured outputs)**: se manda a la API un JSON Schema y Claude solo
  puede generar JSON que lo cumpla. El esquema sale del modelo Pydantic `ReporteFalla`.
- **Prompts versionados**: el system prompt vive en un archivo `.md` con versión en el nombre.
  Si se cambia, se crea `_v2` y cada respuesta dice con qué versión se generó; así se pueden
  comparar versiones en las evaluaciones de la fase 6.
- **Fakes en las pruebas**: `tests/fake_llm.py` imita al SDK (mismos objetos `Message` y los
  mismos tipos de error). Las pruebas revisan qué se le mandaría a Claude sin gastar nada.

## Decisiones

- **Reintentos los hace el SDK**, no un ciclo propio: ante errores de conexión, timeouts, 429
  y 5xx (incluido 529 "saturado") reintenta solo con espera creciente y respeta `retry-after`
  (`ANTHROPIC_MAX_RETRIES`, por defecto 2). Un error a la mitad de un stream no se reintenta:
  llega como evento `error`.
- **El stream se abre antes de responder**: entrar al `with` del stream es lo que manda la
  petición a Anthropic. Se hace en una dependencia de FastAPI, así que una clave inválida o un
  429 llegan como error HTTP real, no como un 200 con un evento de error.
- **Salida estructurada en vez de "tool use forzado"**: `tool_choice` forzado da 400 en Sonnet
  5.5, que es uno de los modelos permitidos.
- **`messages.create` + validación propia en vez de `messages.parse`**: así se conserva el texto
  que devolvió Claude para mandárselo de vuelta con el error en el reintento (máximo uno).
- **Validación contra inventos sin exigir texto literal**: `equipo_codigo` y `codigo_alarma` se
  comparan normalizados ("ex03", "EX 03" y "EX-03" son lo mismo; "EX-031" no). Si el código no
  aparece en el texto, se pone en `null` y se explica en `advertencias`; no se responde 422.
  Un código debe tener al menos un número ("la extrusora tres" no es código y se reintenta).
- **`requiere_paro` puede ser `null`** cuando el texto no permite saberlo.
- **`effort: low` y sin `temperature`**: Haiku 5.5 piensa de forma adaptativa; `low` basta para
  estas tareas y abarata. La API actual rechaza `temperature`, `top_p` y `top_k` con 400.
- **Prompts en inglés, respuestas en el idioma del usuario**: los modelos siguen igual de bien
  instrucciones en inglés y el portafolio va también a vacantes de EE. UU.
- **Modelos permitidos**: solo los que tienen precio en `PRECIOS_MODELOS` (Haiku 5.5 y Sonnet
  5.5); cualquier otro responde 422. Así el costo siempre se puede calcular.
- **OCR página por página**: cada página se guarda al terminarla. Si Claude falla en la primera,
  se responde con el error; si falla después, se conservan las páginas ya pagadas y se devuelve
  el error en el campo `error`. La imagen va a 1568 px de lado largo (~2,800 tokens).

Errores de la API:

| Error de Anthropic          | Respondemos | `codigo`            |
|-----------------------------|-------------|---------------------|
| 401 / 403 clave inválida    | 503         | `clave_invalida`    |
| 402 sin créditos            | 503         | `sin_creditos`      |
| 429 límite de uso           | 429         | `limite_de_uso`     |
| 529 / 5xx saturado          | 503         | `saturado`          |
| tiempo agotado              | 504         | `tiempo_agotado`    |
| sin conexión                | 502         | `sin_conexion`      |
| 400 petición inválida       | 502         | `peticion_invalida` |
| Claude se niega a responder | 422         | `rechazo`           |

Sin `ANTHROPIC_API_KEY` los tres endpoints responden 503 y el resto de la app sigue funcionando.

## Escrituras que agrega esta fase

Todas sobre tablas de la app (Postgres), nunca sobre el historial de la planta:

- Migración 002: `ALTER TABLE paginas_manual ADD COLUMN origen_texto` (`'pdf'` u `'ocr'`) y el
  `INSERT` en `schema_migrations` que ya hace el mecanismo de migraciones.
- OCR, por página transcrita: `UPDATE paginas_manual SET texto, requiere_ocr = false,
  origen_texto = 'ocr'`.
- OCR, después de cada página: `UPDATE manuales SET paginas_sin_texto = (conteo de páginas que
  aún requieren OCR)`.

No hay `INSERT` ni `DELETE` nuevos.

## Cómo probarlo

```bash
docker compose up -d db
uv run fastapi dev app/main.py   # http://localhost:8000/docs
```

Revisa primero `GET /health`: debe decir `"ia": "configurada"`.

**Chat** — `POST /v1/chat`:

```json
{"mensajes": [{"rol": "user", "contenido": "¿Qué reviso si una extrusora vibra al arrancar?"}]}
```

En `/docs` la respuesta llega completa al final; para verla en vivo:

```bash
curl -N -X POST http://localhost:8000/v1/chat -H "Content-Type: application/json" \
  -d '{"mensajes":[{"rol":"user","contenido":"¿Qué es lockout/tagout?"}]}'
```

Para seguir la conversación se manda todo el historial, alternando `user` y `assistant`, y
terminando en `user`. Opcional: `"modelo": "claude-sonnet-5-5"`.

**Reporte estructurado** — `POST /v1/reportes/estructurar`:

```json
{"texto": "la ex 03 empezó a vibrar fuerte y se botó con E-214 a las 3am, olía a quemado"}
```

Prueba también un reporte sin códigos (`"la extrusora 3 vibra mucho"`): deben salir en `null`.

**OCR** — `GET /v1/manuales` para copiar el `id` del manual `halverd-hx-90-extruder-manual.pdf`
(tiene `paginas_sin_texto: 1`), luego `POST /v1/manuales/{id}/ocr` (opcional `limite`, de 1 a
5). Después `GET /v1/manuales/{id}/paginas/10` muestra el texto con `origen_texto: "ocr"`.
Una segunda llamada ya no gasta: no quedan páginas pendientes.

**Pruebas**:

```bash
uv run pytest            # 86 pruebas, sin llamar a la API
uv run pytest -m live -s # 3 pruebas contra la API real (cuestan menos de un décimo de centavo)
```

## Costo aproximado (Haiku 5.5)

| Endpoint | Costo típico | Notas |
|---|---|---|
| Chat, pregunta corta | ~$0.0001 | Respuestas largas, hasta ~$0.004 (8,000 tokens de salida) |
| Reporte estructurado | ~$0.0002 | El doble si hubo reintento |
| OCR | ~$0.0004 por página | Máximo 5 páginas por llamada: ~$0.002 |

Corrida live de esta fase (3 pruebas): chat $0.000093 + reporte $0.000213 + OCR $0.000390 =
**$0.000696 USD**. Con Sonnet 5.5 los costos son unas 20 veces mayores.

## Pendientes para fases siguientes

- Fase 3: el chat responderá con fragmentos de los manuales y la página citada (RAG); el texto
  transcrito por OCR ya entra en esa búsqueda.
- Fase 4: herramientas para consultar el historial de la planta en solo lectura.
