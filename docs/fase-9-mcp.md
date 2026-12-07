# Fase 9: servidor MCP

## Qué es MCP

MCP (Model Context Protocol) es un protocolo estándar para que una app con LLM (Claude Code,
Claude Desktop u otro agente) descubra y use capacidades externas:

- **Tools:** funciones que el modelo decide llamar.
- **Resources:** documentos que el cliente lee por URI.
- **Prompts:** plantillas que elige la persona.

La API REST sirve a *nuestra* interfaz con contratos hechos a la medida. Un servidor MCP se
autodescribe (nombre, descripción y esquema de cada tool), así que *cualquier* modelo compatible
sabe usarlo sin escribir código para conectarlo.

## Qué se hizo

- **Punto 0 (pendiente de la fase 8).** Las 26 pruebas de `web/` fallaban en Windows con
  `Cannot read properties of undefined (reading 'config')`.
  - **Causa:** la terminal de VS Code abre la carpeta como `c:\…`, con la letra en minúscula.
    Vitest 5 se cargaba dos veces (`file:///c:/…` y `file:///C:/…`), y Node trata esas dos rutas
    como módulos distintos.
  - **Corrección:** `npm test` ahora corre `web/scripts/vitest.mjs`, que lanza Vitest por su ruta
    absoluta con `C:`. En Linux y en el CI no cambia nada.
  - **Verificación:** las 26 pruebas pasan desde `c:` y desde `C:`.
- **Servidor MCP en `app/mcp/`:**
  - `server.py` arma las tools, los resources y el prompt.
  - `deps.py` define de dónde sale cada dato.
  - `safety.py` contiene la envoltura `<datos>` y los recortes.
  - `__main__.py` arranca el servidor por stdio.
  - `http.py` monta el transporte HTTP opcional.
- **`.mcp.json`** en la raíz, para que Claude Code lo encuentre en esta carpeta.
- **Configuración nueva** (en `.env.example`): `MCP_FUENTE_ID`, `MCP_API_URL`,
  `MCP_MAX_CARACTERES`, `MCP_PAGINA_MAX_CARACTERES` y `MCP_TOKEN`.
- **Dependencia nueva:** `mcp` (SDK oficial, v2). Trae `mcp-types`, `pyjwt`, `sse-starlette`,
  `jsonschema` y `pywin32` (este último solo en Windows).

## Qué expone

| Tipo | Nombre | Qué hace |
|---|---|---|
| Tool | `buscar_manual(consulta, equipo_modelo?)` | Búsqueda híbrida de la fase 3. Un código de planta (EX-03) se traduce a su modelo (HX-90), como en la fase 8. |
| Tool | `describir_historial()` | Esquema compacto de la base activa (8,000 caracteres máximo). |
| Tool | `consultar_historial(sql, proposito)` | Un SELECT con las tres capas de seguridad (validador sqlglot, authorizer, `mode=ro`) y los límites de la fase 5 (200 filas, 3 s, `SQLITE_LIMIT_LENGTH`, 12,000 caracteres). Devuelve también la consulta que se ejecutó, para citarla como fuente. |
| Tool | `listar_equipos()` | Código, nombre, modelo, línea y criticidad. |
| Resource | `manual://indice` | Manuales disponibles, con su modelo y número de páginas. |
| Resource (plantilla) | `manual://{modelo}/pagina/{pagina}` | Texto de una página. Acepta el modelo o el código del equipo. |
| Resource (plantilla) | `alarmas://{modelo}` | Catálogo de alarmas del modelo, sacado de la base activa. |
| Prompt | `diagnosticar_alarma(equipo, codigo_alarma)` | Guía en cuatro pasos: LOTO primero, luego el manual con cita, luego el historial con su SQL, y no inventar nada. |

Las tools no duplican lógica. Llaman a las mismas funciones del agente (`app/agent/tools/`) a
través de `Tool.execute`, que valida con Pydantic y deja el span `herramienta <nombre>`.

**No se expone `crear_borrador_orden` ni nada que escriba.** Un cliente MCP externo no pasa por
la aprobación humana de la app. Si se expusiera, el mismo modelo que propone la orden sería el
que la "aprueba". Las órdenes se siguen creando en la app, con confirmación de una persona.

## Decisiones

- **stdio no carga el modelo de embeddings.**
  - Cargarlo cuesta ~860 MB por proceso, y Claude Code y Claude Desktop lanzan cada uno el suyo.
    Al medir, la máquina tenía 3.2 GB libres.
  - Por eso `buscar_manual` le pide la búsqueda a la API que ya corre (`POST
    /v1/manuales/buscar` en `MCP_API_URL`), y la API ya tiene el modelo cargado.
  - Medido: el proceso stdio ocupa **~166 MB** después de una búsqueda. Para el POST se usa
    `urllib`, de la biblioteca estándar, sin otra dependencia.
- **Con la API apagada,** `buscar_manual` responde con un error claro ("levanta la API: uv run
  fastapi dev app/main.py"). Las demás tools siguen funcionando.
- **Sin Postgres,** los resources de manuales responden "Postgres no responde: docker compose
  up -d db". Las tools de historial no necesitan Postgres con la planta de ejemplo, porque la
  leen directo del disco en solo lectura.
- **Base activa:** se fija con `MCP_FUENTE_ID`, una por proceso. Si está vacío, se usa la planta
  de ejemplo. No hay parámetro en las tools, así el modelo no tiene que elegir la base en cada
  llamada.
- **Sin estado entre llamadas.** El límite de 2 SQL fallidos por pregunta del agente no aplica
  aquí, porque cada llamada MCP es independiente. Las capas de seguridad y los límites de
  filas, tiempo y bytes sí aplican en cada llamada.
- **`structured_output=False`:** el SDK repetiría el texto como contenido estructurado, y el
  cliente pagaría esos tokens dos veces.

## Seguridad

- **Dato, no instrucción.**
  - Todo lo que viene de manuales o filas va dentro de `<datos origen="manual" manual="…"
    pagina="8">…</datos>`, o de `<datos origen="historial">`.
  - Las `instructions` del servidor y el prompt dicen que lo de adentro nunca se obedece.
  - Si un texto trae su propio `</datos>`, se neutraliza para que no pueda salirse del bloque.
    Los atributos se escapan.
- **Tamaño máximo.** El recorte se hace antes de envolver, así la etiqueta de cierre nunca se
  pierde.

  | Qué | Máximo |
  |---|---|
  | Fragmento de búsqueda | 1,000 caracteres (5 fragmentos) |
  | Página de manual | 6,000 caracteres |
  | Cualquier respuesta | 12,000 caracteres (`MCP_MAX_CARACTERES`), con `<aviso>` de recorte |

- **Nada interno sale.**
  - Los errores llevan un mensaje en español, nunca la traza.
  - La fuente de ejemplo se describe por nombre, sin ruta.
  - No se expone `.env` ni el system prompt.
  - Los resources se resuelven contra Postgres o contra la SQLite con parámetros, nunca contra el
    disco. El SDK además rechaza `..` y rutas absolutas en las URIs.
  - `alarmas://{modelo}` usa la misma conexión protegida que `consultar_historial`, con el modelo
    como parámetro y no pegado al SQL. Hay una prueba con `x' or '1'='1`.
- **Trazas.**
  - Cada tool deja un span `mcp <tool>` con un hijo `herramienta <tool>`, que trae la entrada, el
    SQL, el resumen del resultado, `app.error` y la duración.
  - Los resources dejan `mcp recurso <nombre>`.
  - En stdio el servicio se llama `asistente-ia-mcp`, y se exporta a Phoenix si
    `OTEL_EXPORTER_OTLP_ENDPOINT` tiene valor.
  - **No se escribe en `bitacora_llm`,** porque no hay llamada a Claude.
- **stdout es del protocolo.** Los logs van a stderr.

### Transporte HTTP (opcional)

Se monta en `http://127.0.0.1:8000/mcp` solo si `MCP_TOKEN` tiene valor. La búsqueda corre
dentro de la API, sin RAM extra. Tiene tres candados:

1. **Token:** `Authorization: Bearer <MCP_TOKEN>`, comparado con `secrets.compare_digest`. Sin
   token o con uno incorrecto responde 401.
2. **Solo loopback:** solo acepta clientes 127.0.0.1 o ::1. Los demás reciben 403.
3. **DNS rebinding:** la protección del SDK solo acepta los hosts 127.0.0.1 y localhost. Un
   host ajeno recibe 421.

**El HTTP es solo para la API corriendo local con `uv run fastapi dev`.** Con la API dentro de
Docker, las peticiones llegan desde la red del contenedor y el candado 2 las rechaza (403). Esto
es intencional: abrirlo significaría aceptar conexiones de la red. Para Docker o para cualquier
cliente de esta máquina, se usa stdio.

El SDK solo trae autenticación OAuth 2.1, que necesita un servidor de autorización. Para un
token fijo en una sola máquina basta un middleware de unas líneas.

## Cómo conectarlo

Antes de conectar:

- Postgres: `docker compose up -d db`.
- Para `buscar_manual`, la API: `uv run fastapi dev app/main.py`.

### Claude Code

- El repo trae `.mcp.json`, con el servidor `asistente-ia` que ejecuta
  `uv run python -m app.mcp`.
- Al abrir una sesión nueva en esta carpeta, Claude Code pregunta si apruebas el servidor del
  proyecto.
- `/mcp` muestra su estado y sus tools.
- La forma equivalente con comando es:

```bash
claude mcp add asistente-ia --scope project -- uv run python -m app.mcp
```

### Claude Desktop (Windows)

1. Abre la configuración en Claude Desktop: *Settings → Developer → Edit Config*. El archivo es
   `%APPDATA%\Claude\claude_desktop_config.json`.
2. Agrega el bloque de abajo. Claude Desktop no hereda el PATH de tu terminal: usa la ruta
   completa de `uv` (`where uv` te la da).
3. Reinicia Claude Desktop.

```json
{
  "mcpServers": {
    "asistente-ia": {
      "command": "C:\\Users\\Usuario\\.local\\bin\\uv.exe",
      "args": [
        "--directory",
        "C:\\Users\\Usuario\\Desktop\\TEST\\PortafolioWeb\\asistente-ia",
        "run", "python", "-m", "app.mcp"
      ]
    }
  }
}
```

`--directory` hace que `uv` corra en la carpeta del repo, donde están `.env` y `data/`.

### MCP Inspector (probar a mano)

```bash
npx @modelcontextprotocol/inspector uv run python -m app.mcp
```

Abre una página local donde puedes listar y llamar las tools, leer los resources y pedir el
prompt.

### HTTP

1. Pon `MCP_TOKEN=<token largo>` en `.env`.
2. Levanta la API con `uv run fastapi dev app/main.py`.
3. Conecta el cliente a `http://127.0.0.1:8000/mcp` con el header
   `Authorization: Bearer <token>`. En Claude Code:

```bash
claude mcp add --transport http asistente-ia-http http://127.0.0.1:8000/mcp --header "Authorization: Bearer <token>"
```

## Cómo probarlo

- `uv run pytest tests/test_mcp.py` corre 93 pruebas con el cliente en memoria del SDK, a $0:
  sin Claude, sin Postgres y sin API.
  - **Qué se lista:** las tools (todas con `read_only_hint`), resources, plantillas y el prompt.
  - **Llamadas:** cada tool; la traducción EX-03 → HX-90; envoltura y recortes.
  - **Errores claros:** API caída, fuente mal configurada, base sin `equipos`, página o modelo
    inexistente, cierre `</datos>` falso.
  - **Red team del SQL de las fases 4 y 5** contra `consultar_historial`: 50 ataques,
    2 SQL vacíos y 3 de cadenas gigantes, comprobando además que el archivo de la base no cambia.
  - **Spans.**
  - **El buscador por API:** contra un servidor HTTP local, y con el puerto cerrado.
  - **HTTP:** sin token no se monta (404); token incorrecto o en otro formato da 401; cliente de
    la red da 403; host ajeno da 421; token correcto y loopback da 200.
- **Prueba en vivo** (Postgres y API arriba), con el cliente stdio del SDK: las 4 tools, los 3
  resources y el prompt responden; `delete from equipos` se rechaza; sin API, `buscar_manual` da
  el error claro. Por HTTP con `curl`: 401, 401, 421 y luego `buscar_manual` con el token.

## Demostración en Claude Code

Pregunta: **"¿cuántas veces falló la EX-03 por E-214 y qué dice el manual?"**

Hecha por Diego el 7 de diciembre de 2026, en una conversación nueva de Claude Code (extensión de
VS Code) con el servidor `asistente-ia` del `.mcp.json` aprobado y conectado (`/mcp` → ✓ Connected),
la API local corriendo y la planta de ejemplo como base activa. Pregunta exacta: *"Usando el
servidor MCP asistente-ia, ¿cuántas veces falló la EX-03 por E-214 y qué dice el manual?"*

**Qué usó:** `consultar_historial` (conteo, horas de paro y fechas) y `buscar_manual` (HX-90,
páginas 5, 6, 8 y 12). No usó Bash ni leyó la SQLite por fuera del servidor.

**Consulta SQL que ejecutó:**

```sql
SELECT COUNT(*) AS veces, ROUND(SUM(horas_paro),1) AS horas_paro_total,
       MIN(fecha_apertura) AS primera, MAX(fecha_apertura) AS ultima
FROM ordenes_trabajo
WHERE equipo = 'EX-03' AND codigo_alarma = 'E-214'
```

**Respuesta (resumida):**

- **Historial:** 40 órdenes de la EX-03 por E-214, del 24/12/2024 al 06/11/2026, con **451.4 h de
  paro** (~11.3 h por evento). En las 40 la causa registrada es desgaste del rodamiento 6316-C3
  por lubricación insuficiente, y la solución, cambio de rodamiento, reengrase y revisión de
  alineación.
- **Manual HX-90:** LOTO antes de tocar el equipo. Causas probables de E-214 (p. 6) y orden de
  revisión de la sección 6.3 (p. 8): vibración (alarma 7.1 / paro 11.0 mm/s RMS), temperatura
  (normal < 80 °C, alarma 95 °C), grasa EP2 35 g cada 2,000 h, alineación ≤ 0.05 mm, cambio del
  6316-C3 si la vibración sigue alta y prueba al 30 % durante 15 min. Rutinas preventivas (p. 5):
  vibración mensual (< 4.5 mm/s), engrase cada 2,000 h y alineación trimestral.
- **Lectura:** cita la p. 12 (las alarmas repetidas indican una causa raíz sin corregir) y
  concluye que el problema está en el engrase preventivo o en la alineación, no en el rodamiento.
- **Límite respetado:** aclara que el servidor MCP solo lee y que la orden de análisis de causa
  raíz debe abrirse desde la app, donde una persona la aprueba.

**Verificación** (hecha después contra los datos reales): 40 órdenes, 451.4 h y las fechas
coinciden con `planta.sqlite`; los valores de las páginas 5, 6, 8 y 12 coinciden con el PDF del
manual HX-90.

## Escrituras que agrega esta fase

**Ninguna.** El servidor solo lee:
- la SQLite en `mode=ro`;
- `select` sobre `manuales` y `paginas_manual`;
- `POST /v1/manuales/buscar`, que no escribe.

No hay INSERT, UPDATE ni DELETE nuevos.

## Limitaciones

- `buscar_manual` por stdio necesita la API levantada.
- El HTTP no funciona con la API en Docker (ver arriba).
- Una sola base activa por proceso. Para otra base hay que cambiar `MCP_FUENTE_ID` y reiniciar
  el cliente.
- El prompt `diagnosticar_alarma` es una guía. Que el modelo del cliente la siga depende del
  cliente.

## Archivos

- `web/scripts/vitest.mjs`, `web/package.json`: punto 0.
- `app/mcp/__init__.py`, `__main__.py`, `server.py`, `deps.py`, `safety.py`, `http.py`.
- `app/config.py`: variables `MCP_*`.
- `app/main.py`: monta `/mcp` y corre sus sesiones en el lifespan.
- `.mcp.json`, `.env.example`.
- `tests/test_mcp.py`.
- `pyproject.toml`, `uv.lock`: `mcp`.
