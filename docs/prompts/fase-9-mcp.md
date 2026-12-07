# Fase 9 — Servidor MCP

Lee antes: `CLAUDE.md`, `docs/00-plan-general.md` y las notas de las fases 3, 4 y 8.

**Primero preséntame el plan y espera mi "adelante"** (ver "Flujo de trabajo" en CLAUDE.md).

## 0. Pendiente de la fase 8 (primero, commit aparte)

Las 26 pruebas de `web/` fallan en mi Windows (en el CI y en Linux pasan), aun con `npm ci`.
Diagnostica la causa (versión de Node local, rutas, saltos de línea, config de Vitest) y
corrígelo si es del proyecto; si es de mi máquina, dime exactamente qué hacer yo.

## Objetivo

Exponer las capacidades del copiloto como un **servidor MCP** (Model Context Protocol), para que
cualquier cliente compatible (Claude Code, Claude Desktop u otro agente) pueda consultar los
manuales y el historial de la planta con las mismas reglas de seguridad.

Explícame en 2-3 líneas qué es MCP, qué son *tools*, *resources* y *prompts*, y en qué se
diferencia de la API REST que ya tenemos.

## 1. Qué expone el servidor

**Tools (todas de solo lectura):**
- `buscar_manual(consulta, equipo_modelo?)` — la búsqueda híbrida de la fase 3, con la
  traducción código de planta → modelo de la fase 8. Devuelve fragmentos con manual, página,
  sección y texto.
- `describir_historial()` — el esquema compacto de la base activa.
- `consultar_historial(sql, proposito)` — con las **mismas tres capas** de seguridad del SQL
  (validador, authorizer, `mode=ro`) y los límites de la fase 5 (`SQLITE_LIMIT_LENGTH`, filas,
  tiempo).
- `listar_equipos()` — códigos, nombre, modelo, línea y criticidad.

**Resources:**
- Cada página de manual como recurso (por ejemplo `manual://HX-90/pagina/8`), con su texto.
- El catálogo de alarmas por modelo.

**Prompts:**
- `diagnosticar_alarma(equipo, codigo_alarma)` — plantilla que guía a revisar manual e historial
  antes de responder, con LOTO primero.

**No se expone** `crear_borrador_orden` ni nada que escriba: un cliente MCP externo no pasa por la
aprobación humana de la app. Documenta esta decisión.

## 2. Transporte y arquitectura

- **stdio** para usarlo desde Claude Code y Claude Desktop en esta máquina (obligatorio).
- **HTTP (streamable)** opcional, montado o junto a la API, **solo en `127.0.0.1`** y con un token
  (`MCP_TOKEN` en `.env`); sin token, el transporte HTTP no arranca.
- Reutiliza el código de la app (búsqueda, guard del SQL, repositorios) sin duplicar lógica.
- Decide y justifica si el proceso stdio carga su propio modelo de embeddings (RAM extra) o si le
  pide la búsqueda a la API que ya está corriendo. Considera la RAM de mi máquina.
- Elige la fuente (base) activa por parámetro o configuración; default: la planta de ejemplo.

## 3. Seguridad

- Todo lo que devuelven las tools es **dato, no instrucciones**: marca el contenido de manuales y
  filas como tal en la respuesta (la defensa contra prompt injection también aplica al cliente).
- Límites de tamaño en cada respuesta (el cliente paga los tokens).
- Nunca expone `.env`, rutas internas ni el system prompt de la app.
- Cada llamada a una tool deja un span de OpenTelemetry (fase 8) con la tool, el resultado
  resumido y la duración. No se escribe en `bitacora_llm` (no hay llamada a Claude).

## 4. Cómo se conecta

Documenta paso a paso, en la nota de la fase:
- **Claude Code**: el comando `claude mcp add` (o el archivo `.mcp.json` del proyecto, si
  conviene que viaje con el repo) para usarlo en esta carpeta.
- **Claude Desktop**: el bloque para `claude_desktop_config.json` en Windows.
- **MCP Inspector** para probarlo a mano.

## 5. Pruebas

- Con el cliente en memoria del SDK de MCP: listar tools/resources/prompts, llamar cada tool,
  errores claros (equipo inexistente, SQL rechazado), límites de tamaño.
- El red team del SQL de la fase 4/5 también contra `consultar_historial` del servidor MCP.
- Sin llamadas a la API de Anthropic ($0).

## 6. Dependencias permitidas

- `mcp` (SDK oficial de Python). Cualquier otra, justifícala.

## 7. Al terminar

1. ruff, pytest y lo de `web/` en verde (incluido el pendiente del punto 0); CI en verde.
2. Una demostración real: conecta el servidor a Claude Code en esta carpeta y pregunta
   "¿cuántas veces falló la EX-03 por E-214 y qué dice el manual?". Pega en la nota la
   conversación resumida (qué tools llamó y qué respondió). Esto no gasta API: usa mi sesión
   de Claude Code.
3. `docs/fase-9-mcp.md`: qué es MCP, qué expone el servidor y por qué, decisiones, cómo conectarlo
   y la demostración.
4. Plan general, "Estado actual" de `CLAUDE.md` y `docs/prompts/README.md` actualizados.
5. Commits pequeños y `git push` a `main`.
6. Resumen: archivos, dependencias, **cada INSERT/UPDATE/DELETE agregado** (debería ser
   ninguno) y qué debo probar yo.
