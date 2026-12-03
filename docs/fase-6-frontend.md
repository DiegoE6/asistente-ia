# Fase 6: Frontend (Next.js, estilo HMI)

## Qué se hizo

Una interfaz web en `web/` (Next.js 16 con App Router, TypeScript estricto y Tailwind v4) para
usar todo lo que ya hace la API sin abrir `/docs`. Está pensada para escritorio y para el
celular del técnico en piso. Tiene el estilo de un panel de control industrial (HMI/SCADA):
fondo oscuro, ámbar para acciones y pasos en curso, cian para datos, y fotos reales de
maquinaria en duotono.

![Chat con el recorrido del agente](img/fase6-chat-recorrido.webp)

### Pantallas

| Ruta | Qué hace |
|---|---|
| `/` | **Chat.** Selector v1 (agente con herramientas) / v2 (multi-agente) y de fuente de datos. La respuesta llega en streaming. Cada turno se lee como una entrada de bitácora: el chip del equipo, la consola del recorrido (nodos y herramientas, los paralelos en la misma fila), la respuesta en Markdown (con tablas), las citas `[n]` que abren el panel de la cita, la consulta SQL con su tabla de muestra, la tarjeta de aprobación (v2) o del borrador (v1), los avisos de la revisión y el uso (tokens y costo por mensaje y por nodo). Tiene una barra lateral de conversaciones que se reabren con `?c=<id>`. |
| `/ordenes` | **Bandeja de órdenes.** Muestra las pendientes de aprobación de v2 y los borradores de v1, con filtros. Se aprueban o rechazan con el nombre del técnico y un comentario opcional. |
| `/manuales` | Lista y subida de manuales (PDF hasta 50 MB), estado del índice y botón de reindexar. |
| `/manuales/[id]` | Visor por página: texto extraído, imagen de la página y OCR con visión para las páginas escaneadas (muestra el costo). |
| `/fuentes` | Lista y subida de bases (SQLite/CSV/Excel). Se pueden borrar todas menos la de ejemplo. |
| `/fuentes/[id]` | Esquema de la base: tablas, columnas y filas de muestra. |

En la barra superior hay un indicador de salud (LED y un popover con la base, la clave de IA y el
índice) y el cambio de tema (oscuro por defecto, claro opcional, guardado en `localStorage`).
Todas las pantallas tienen estados de vacío, de carga y de error. Los 503 traen un mensaje que
dice qué falta, por ejemplo la `ANTHROPIC_API_KEY` o la base.

### Chip del equipo

Cuando el turno identifica un equipo, arriba de la respuesta aparece un chip con la miniatura en
duotono de su tipo, el código en IBM Plex Mono y la línea y el área. En v2 el código sale del
evento `ruta` del router (`equipo_codigo`). En v1 sale de los códigos tipo `EX-03` que aparezcan en
la pregunta: se prueban hasta 3. Los datos vienen de `GET /v1/fuentes/{id}/equipos/{codigo}`.

## Conceptos nuevos

- **Rewrites de Next como proxy.** El navegador solo habla con Next (`/api/*`) y Next reenvía a
  la API (`API_URL`, por defecto `http://localhost:8000`). Así no hace falta CORS y la dirección
  de la API no queda en el código del navegador.
- **SSE con `fetch` + `ReadableStream` en lugar de `EventSource`.** `EventSource` solo hace GET
  y el agente se llama con POST y un cuerpo JSON. Con `fetch` se lee el cuerpo por pedazos y un
  parser propio (`lib/sse.ts`) arma los eventos: separa por línea en blanco, acepta CRLF aunque
  el `\r` y el `\n` lleguen en pedazos distintos, y junta varias líneas `data:`.
- **Reducer del chat.** Todo el estado de un turno (`lib/chat-reducer.ts`) cambia con una
  función pura `(estado, acción) → estado`. Eso permite probarlo con Vitest sin navegador. El
  texto que llega muy seguido se junta en un `requestAnimationFrame` para no renderizar en cada
  token.
- **Cache Components** (`cacheComponents` en Next 16). Lo que lee la URL (`useSearchParams`,
  `usePathname`) debe ir dentro de `<Suspense>`. Las rutas no se desmontan al navegar: se
  esconden con `<Activity>`, así que el stream del agente se arranca desde el clic y no desde un
  efecto.
- **Duotono con CSS.** La foto se pone en escala de grises y encima van dos capas, una con
  `lighten` (el color oscuro) y otra con `multiply` (el claro). Los dos tonos cambian con el tema.

## Decisiones

- **`compress: false` en Next.** Si Next comprime, junta el SSE en bloques y el texto aparece de
  golpe. La API ya manda `Cache-Control: no-cache` y `X-Accel-Buffering: no`, y hay una prueba en
  pytest que lo verifica. Medido con un cliente por pedazos: `next dev` entregó 33 pedazos de
  texto, `next start` 37 y la imagen standalone también, sin `content-encoding`.
- **Límites del proxy subidos** (`experimental` en `next.config.ts`):
  - `proxyClientMaxBodySize: "55mb"`: el valor por defecto (10 MB) aplica también a los
    rewrites y cortaba la subida de un PDF grande, que se quedaba colgada.
  - `proxyTimeout: 300000`: el valor por defecto (30 s sin actividad) cortaba la subida y la
    indexación.

  Con los dos cambios, un PDF de 20 MB subió en 50 s y devolvió 201.
- **`output: "standalone"`** para una imagen Docker chica (332 MB, `node:22-alpine`, usuario
  `node`).
- **Fuentes:** Barlow y Barlow Semi Condensed para la interfaz, IBM Plex Mono para códigos,
  SQL, tokens y costo. Se cargan con `next/font`, sin peticiones a Google en tiempo de uso.
- **Costo en USD con formato propio.** `Intl` en es-MX escribe "USD 0.00", así que el costo se
  formatea a mano como `$0.003591 USD`.
- **Fotos reales con licencia libre**, recortadas, en WebP y servidas con `next/image`. Los
  autores, las ligas y las licencias están en
  [`web/public/img/CREDITOS.md`](../web/public/img/CREDITOS.md).
  - La extrusora de Wikimedia se verificó en su página: es CC0.
  - La inyectora es la de Aditi Toys (Unsplash), recortada para sacar el logotipo: no se
    encontró una sin logotipos donde la máquina principal fuera una inyectora.
- **Choque con Tailwind.** Tailwind v4 trae las utilidades `collapse` (`visibility: collapse`) e
  `inset`, que pisaban clases mías con el mismo nombre y escondían el contenido de la consola.
  Las mías se llaman ahora `expander` y `well`.
- **Animaciones** con las skills de Emil Kowalski (ver la revisión abajo):
  - son cortas, con curvas `ease-out` propias;
  - nunca bloquean la acción;
  - se apagan con `prefers-reduced-motion`.

### Cambios en el backend

Ninguno agrega dependencias.

- Cambios en eventos y en la revisión (commit `eb5a808`):
  - El evento `sql` trae `columnas` y `muestra` (hasta 20 filas, textos recortados). Esas filas
    van al navegador, no al modelo.
  - El router de v2 manda el evento `ruta`.
  - `revision_salida` acepta como fuente una orden aprobada **o rechazada**. Quita el falso aviso
    documentado en la fase 5.
- Endpoints nuevos, todos de solo lectura (commit `78d68fd`):
  - `GET /v1/manuales/{id}/paginas/{n}/imagen`: PNG de la página, con caché en disco.
  - `GET /v1/conversaciones` (paginada) y `GET /v1/conversaciones/{id}/turnos`.
  - `GET /v2/agente/pendientes`: las órdenes que esperan aprobación (era una limitación de la
    fase 5).
  - `GET /v1/fuentes/{id}/equipos/{codigo}`: los datos del chip.
  - `/health` agrega `indice`.

## Escrituras que agrega esta fase

**Ningún INSERT, UPDATE ni DELETE nuevo en SQL.** Lo único nuevo que escribe es la caché de
imágenes de página en disco (`DATA_DIR/cache/paginas`), que se borra junto con el manual.

La interfaz sí dispara escrituras que ya existían, siempre con una acción explícita de la persona:

| Acción en la interfaz | Escritura (ya existente) |
|---|---|
| Subir o borrar una fuente | INSERT / DELETE en `fuentes_datos` (y el archivo SQLite) |
| Subir o borrar un manual | INSERT / DELETE en `manuales` y `paginas_manual` |
| OCR de una página | UPDATE de `paginas_manual` |
| Reindexar un manual | DELETE + INSERT en `fragmentos_manual` |
| Confirmar o descartar un borrador (v1) | UPDATE del estado de `ordenes_borrador` |
| Preguntar al agente | INSERT en `conversaciones` y `mensajes`; en v2, escrituras del checkpointer |
| Aprobar o rechazar una orden (v2) | INSERT … ON CONFLICT DO NOTHING en `ordenes_borrador` |

Ninguna escribe sobre el historial de la planta.

## Calidad

- `npm run lint`, `npm run typecheck`, `npm test` (Vitest, 23 pruebas del parser SSE, del reducer
  y de los formatos) y `npm run build`. Un job `web` nuevo en el CI de GitHub los corre.
- **Accesibilidad:**
  - el contraste cumple AA en los dos temas: se subió el gris de texto secundario oscuro a
    `#919dab` y el verde claro a `#1a7040`, porque daban 4.2 y 4.43;
  - la respuesta usa `aria-live` y `aria-busy`;
  - se puede usar todo con teclado: hay un enlace para saltar al contenido, `Esc` cierra el panel
    de la cita y el foco regresa al botón que lo abrió;
  - las etiquetas de los botones con ícono están en español.
- Se probó en 375 px y en 1440 px.

### Revisión de animaciones (skill review-animations)

| Elemento | Duración | Nota |
|---|---|---|
| Botones (press) | 120 ms | `scale(0.98)`, solo con puntero |
| Paso nuevo del recorrido | 150 ms | `@starting-style` |
| Tarjetas (aprobación, borrador) | 200 ms | desde `scale(0.97)` |
| Popover de salud | 150 ms | crece desde la esquina del botón (se corrigió: crecía desde el centro) |
| Panel de la cita | 250 ms al abrir, 200 ms al cerrar | cerrado queda `visibility: hidden` (se corrigió: se asomaba en diagonal en móvil) |
| Expandir el recorrido o el SQL | 200 ms | `grid-template-rows` |
| LED "en curso" | pulso infinito | apagado con movimiento reducido |

Veredicto: aprobado. Queda un detalle menor: con movimiento reducido, la barra de conversaciones
en móvil aparece sin fundido.

## Prueba con la API real

Se probaron con Claude Haiku 5.5, en el navegador:

| Pregunta | Versión | Costo |
|---|---|---|
| Alarma E-214 en la EX-03 (manual + historial en paralelo, citas) | v2 | $0.003591 a $0.003756 (3 veces) |
| Orden preventiva para el chiller CH-01, aprobada por "Ana López" con comentario | v2 | $0.001064 |
| Correctivas de la EX-03 | v2 | $0.001503 |
| Correctivas de la IN-02 en 2026 (tabla SQL) | v1 | $0.001739 |
| Mantenimiento del compresor según el manual (citas) | v1 | $0.001556 |
| Borrador de orden para la IN-02, confirmado en la bandeja por "Luis Garza" | v1 | $0.004597 |
| "Hola" (prueba de que el texto llega por pedazos) | v1 | ~$0.00038 (3 veces) |

**Costo total de la fase: $0.022665 USD** (sumado de la base). No se usó OCR.

## Cómo probarlo

Con la API corriendo en el puerto 8000 (ver el README):

```bash
cd web
npm install
npm run dev            # http://localhost:3000
npm test               # pruebas de Vitest
```

Todo en Docker (el servicio `web` va en un perfil para no levantarlo siempre):

```bash
docker compose --profile web up --build   # http://localhost:3000
```

Qué revisar:

1. En `/`, elige v2 y toca el ejemplo de la EX-03.
   - El recorrido muestra el manual y el historial en paralelo.
   - Toca una cita `[1]`: abre la página del manual.
2. Toca el ejemplo del CH-01: aparece la tarjeta de aprobación. Apruébala con tu nombre y revisa
   que la orden salga en `/ordenes` como confirmada.
3. Cambia a v1 y pregunta por la IN-02: abre "Consulta SQL" para ver la consulta y la tabla.
4. En el celular (o con 375 px en las herramientas del navegador) abre la barra de
   conversaciones y una cita.

## Capturas

| Escritorio | Móvil |
|---|---|
| ![Chat vacío](img/fase6-chat-vacio.webp) | ![Chat vacío en móvil](img/fase6-movil-vacio.webp) |
| ![Cita abierta](img/fase6-chat-cita.webp) | ![Cita en móvil](img/fase6-movil-cita.webp) |
| ![Aprobación de una orden](img/fase6-chat-aprobacion.webp) | ![Chat en móvil](img/fase6-movil-chat.webp) |
| ![Orden aprobada](img/fase6-chat-orden-aprobada.webp) | ![Conversaciones en móvil](img/fase6-movil-conversaciones.webp) |
| ![Consulta SQL en v1](img/fase6-chat-v1-sql.webp) | ![Órdenes en móvil](img/fase6-movil-ordenes.webp) |
| ![Borrador en v1](img/fase6-chat-v1-borrador.webp) | |
| ![Tema claro](img/fase6-chat-claro.webp) | |
| ![Bandeja de órdenes](img/fase6-ordenes.webp) | |
| ![Manuales](img/fase6-manuales.webp) | |
| ![Visor del manual](img/fase6-visor-manual.webp) | |
| ![Esquema de una fuente](img/fase6-fuente-esquema.webp) | |

## Dependencias nuevas (solo en `web/`)

- `next`, `react`, `react-dom`, `typescript`.
- `tailwindcss`, `@tailwindcss/turbopack`.
- `eslint`, `eslint-config-next`.
- `@types/*`.
- `react-markdown` y `remark-gfm`: Markdown y tablas en las respuestas y las citas.
- `lucide-react`: íconos.
- `vitest`: pruebas.

El backend no agrega dependencias. Playwright se usó solo de forma temporal, fuera del repo, para
las capturas.

## Limitaciones conocidas

- **No hay autenticación.** Cualquiera que llegue a la interfaz puede aprobar órdenes. Se resuelve
  en la fase 11 (deploy).
- **Las conversaciones reabiertas muestran solo el texto.** No traen el recorrido, las citas ni
  la tabla SQL, porque esos eventos no se guardan.
- **La foto de la inyectora es un recorte** de una imagen con logotipo.
- **En v1 el chip prueba cualquier código** con forma `XX-00` de la pregunta. Si es un modelo y
  no un equipo (por ejemplo `HX-90`), la API responde 404 y queda un error en la consola; el chip
  no aparece.
- **A veces el modelo deja frases en inglés** de los manuales dentro de la respuesta.
- **`API_URL` se fija al construir la imagen Docker**, porque los rewrites se resuelven en el
  build. Para otra dirección hay que reconstruir con `--build-arg API_URL=...`.
