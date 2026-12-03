# Fase 2 — Chat con Claude

Lee antes: `CLAUDE.md`, `docs/00-plan-general.md` y `docs/fase-1-datos-planta.md`.

**Primero preséntame el plan y espera mi "adelante"** (ver "Flujo de trabajo" en CLAUDE.md).

## Objetivo

Primera integración con la API de Anthropic. Todavía **sin RAG ni herramientas** (fases 3 y 4):
aquí se construye la base sobre la que se apoyará el agente.

1. Un chat de mantenimiento con respuestas en **streaming**.
2. Una **salida estructurada**: convertir un reporte de falla escrito a mano en datos validados.
3. **OCR con visión** de las páginas de manual marcadas con `requiere_ocr`.

## 1. Cliente de Claude (`app/llm/`)

- Un solo lugar que crea el cliente `anthropic` con la clave de `Settings` (`SecretStr`),
  `ANTHROPIC_MODEL` como modelo por defecto, timeout y reintentos configurados.
  Explica en 2-3 líneas qué reintenta el SDK por su cuenta (429, 5xx, errores de conexión).
- Si `ANTHROPIC_API_KEY` no está configurada, los endpoints de IA responden **503** con un
  mensaje claro en español; el resto de la app sigue funcionando y `/health` lo indica.
- Errores de la API traducidos a respuestas en español: clave inválida (401), sin créditos o
  límite de uso (429), modelo saturado (529/503), tiempo agotado.
- **Costo por llamada**: función que calcula tokens de entrada/salida y costo en USD a partir de
  una tabla de precios por modelo en `Settings` (Haiku 5.5: $0.10 / $0.50 por millón de tokens;
  Sonnet 5.5: $2 / $10). Cada respuesta de IA devuelve `uso: {modelo, tokens_entrada,
  tokens_salida, costo_usd}` y se registra en el log. La bitácora en base es de la fase 7.

## 2. Prompts versionados (`app/prompts/`)

- Los system prompts viven en archivos de texto (`mantenimiento_v1.md`, `reporte_falla_v1.md`,
  `ocr_v1.md`), no escritos dentro del código.
- Cada respuesta indica qué versión de prompt usó (`prompt_version`).
- El prompt de mantenimiento: responde en el idioma de la pregunta, tono de técnico experimentado,
  prioriza seguridad (lockout/tagout antes de intervenir un equipo), y **dice claramente que
  todavía no tiene acceso a manuales ni historial** en lugar de inventar códigos de alarma,
  números de parte o valores.

## 3. Endpoints

- `POST /v1/chat` — recibe `mensajes` (historial `[{rol, contenido}]`, máximo configurable) y
  opcional `modelo`. Responde por **Server-Sent Events**: eventos `texto` (fragmentos),
  `uso` (al final) y `error`. Explica en 2-3 líneas qué es SSE y por qué se usa aquí.
  La conversación no se guarda en servidor todavía (memoria = fase 4).
- `POST /v1/reportes/estructurar` — recibe un texto libre como
  *"la EX-03 empezó a vibrar fuerte y se botó con E-214 a las 3am, olía a quemado"* y devuelve
  un objeto validado con Pydantic: `equipo_codigo`, `codigo_alarma`, `sintomas` (lista),
  `severidad` (baja | media | alta | critica), `categoria` (mecanica | electrica | neumatica |
  hidraulica | control | otra), `requiere_paro` (bool), `resumen`. Los campos que el texto no
  mencione van en `null`, nunca inventados.
  Usa **structured outputs** de la API si la versión del SDK lo soporta; si no, tool use con
  `tool_choice` forzado y el JSON Schema del modelo Pydantic. Explica cuál usaste y por qué.
  Si la respuesta no pasa la validación, un reintento con el error; si vuelve a fallar, 422.
- `POST /v1/manuales/{id}/ocr` — para las páginas con `requiere_ocr = true`: renderiza la
  página a imagen con pymupdf, la manda a Claude con visión y guarda el texto transcrito.
  - Migración `002`: columna `origen_texto` en `paginas_manual` (`pdf` | `ocr`).
  - Límite de páginas por llamada (configurable, default 5) para no gastar de más.
  - El prompt de OCR transcribe fielmente (tablas como Markdown) y no agrega nada que no esté
    en la imagen.
  - Devuelve cuántas páginas procesó, el uso y el costo total.

## 4. Pruebas sin gastar créditos

- **Ninguna prueba normal llama a la API real.** Reemplaza el cliente con un fake (inyección de
  dependencias de FastAPI) que devuelve respuestas y eventos de streaming simulados.
- Prueba: streaming SSE completo, cálculo de costo, error de clave inválida, 503 sin clave,
  salida estructurada válida, reintento cuando el JSON viene mal, OCR que actualiza la página.
- Además, `tests/live/` con 2-3 pruebas contra la API real (chat corto, reporte estructurado,
  OCR de la página 10 del manual HX-90), marcadas con `@pytest.mark.live` y **excluidas por
  default** (configura pytest para que solo corran con `uv run pytest -m live`). El CI nunca
  las corre.

## 5. Dependencias permitidas

- `anthropic`

## 6. Al terminar

1. `uv run ruff check .`, `uv run ruff format --check .` y `uv run pytest` en verde.
2. Corre **una sola vez** `uv run pytest -m live` para confirmar que la integración real
   funciona, y reporta el costo total de esa corrida.
3. `docs/fase-2-chat-claude.md`: qué se hizo, decisiones, cómo probar cada endpoint desde
   `/docs` (con ejemplos de entrada) y cuánto cuesta aproximadamente cada uno.
4. Marca la fase 2 en `docs/00-plan-general.md`, actualiza "Estado actual" en `CLAUDE.md` y
   el estado en `docs/prompts/README.md`.
5. Commits pequeños y `git push` a `main`.
6. Resumen corto: archivos, dependencias, **cada INSERT/UPDATE/DELETE agregado** (el OCR hace
   UPDATE en `paginas_manual`), costo de la corrida live y qué debo probar yo.
