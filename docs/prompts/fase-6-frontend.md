# Fase 6 — Frontend

Lee antes: `CLAUDE.md`, `docs/00-plan-general.md` (el frontend se adelantó a la fase 6) y las notas
de las fases 1 a 5, sobre todo los endpoints y los eventos SSE de `/v1/agente` y `/v2/agente`.

**Primero preséntame el plan y espera mi "adelante"** (ver "Flujo de trabajo" en CLAUDE.md).

## Objetivo

Una app web para **usar y mostrar** el copiloto, pensada para un técnico de mantenimiento: que
funcione bien en computadora **y en celular** (el técnico está en piso de planta), y que muestre
**cómo llegó a la respuesta** (herramientas, SQL, citas), no solo el texto.

## 1. Stack y ubicación

- Carpeta `web/` en este mismo repo (monorepo). **Next.js (App Router) + TypeScript estricto +
  Tailwind v4** (configuración con `@theme` en CSS), igual que mis otros proyectos.
- Para diseño y animación usa las skills de Emil Kowalski: instálalas con
  `npx skills@latest add` (`emil-design-eng`, `animate`, `review-animations`) y síguelas.
  Revisa las animaciones con `review-animations` antes de cerrar.
- El frontend habla con la API por **rewrites de Next** (`/api/*` → `http://localhost:8000/*`,
  configurable con una variable), para evitar CORS en desarrollo. Explica en 2-3 líneas por qué.
- Textos de la UI en español; formato de fechas y dinero `es-MX` (el costo de la API en USD).
- Sin autenticación por ahora (demo local); se documenta como limitación (llega en la fase 11).

## 1.1 Estilo visual: panel de control industrial (HMI)

Que se vea **distinto** a un chat genérico de IA. La referencia son las pantallas HMI/SCADA de
una planta, pero con UX moderna y cuidada:

- **Oscuro por defecto** (grafito, no negro puro), con tema claro opcional según el sistema.
- **Acentos**: ámbar para acciones y "en curso", cian para datos e información; verde, rojo y
  amarillo **solo** para estados (OK, falla, advertencia), como en una HMI real.
- **Tipografía**: una sans técnica para la interfaz y una **monoespaciada** para códigos
  (EX-03, E-214), SQL, cifras y el recorrido del agente (`tabular-nums`).
- **Detalles de panel**: indicadores tipo LED para el estado, etiquetas de línea/área, retícula
  sutil de fondo, el recorrido del agente con estética de consola (`> consultando historial…`).
- Usa la skill `frontend-design` además de las de Emil Kowalski para definir la dirección visual,
  y evita el aspecto de plantilla (nada de gradientes morados ni tarjetas genéricas).
- Buena UX ante todo: jerarquía clara, legible en celular a pie de máquina, contraste AA.

## 1.2 Imágenes reales (no dibujadas en código)

La app usa **fotografías reales** de equipo industrial, **no** ilustraciones hechas con SVG, CSS o
canvas:

- **Fuentes con licencia libre para uso comercial** (por ejemplo Unsplash o Pexels). Descárgalas a
  `web/public/img/` (optimizadas, WebP, tamaño razonable) y registra cada una en
  `web/public/img/CREDITOS.md` con autor, liga original y licencia.
- **Sin marcas ni logotipos visibles** (los equipos de ejemplo son de una marca ficticia), sin
  personas identificables y sin texto que contradiga los datos de la planta.
- **Dónde se usan**: una foto por tipo de equipo (extrusora, inyectora, compresor, chiller,
  banda), en la pantalla de inicio del chat (estado vacío con preguntas de ejemplo), en las
  tarjetas de equipo y de orden, y como portada de cada manual.
- **Tratamiento**: duotono cian/grafito con CSS (filtros o `mix-blend-mode`) sobre la foto real,
  para que todas se vean de la misma familia. Siempre con `next/image`, `alt` descriptivo en
  español y tamaño reservado (sin saltos de layout).
- En el plan, **lista las fotos que propones** (qué muestra cada una, liga y licencia) para
  revisarlas antes de usarlas.

## 2. Pantallas

1. **Chat con el agente** (pantalla principal)
   - Selector **v1 (un agente) / v2 (multi-agente)** y selector de base (fuente) activa.
   - Respuesta en **streaming**. Como el SSE es por `POST`, no sirve `EventSource`: usa `fetch`
     con `ReadableStream` y un parser de SSE propio. Explica en 2-3 líneas por qué.
   - **Recorrido visible** del agente mientras trabaja: "Buscando en el manual…",
     "Consultando el historial…", nodos del grafo en v2 (con los paralelos lado a lado) y su
     tiempo. Colapsable una vez terminada la respuesta.
   - **SQL** que ejecutó, en un bloque de código colapsable con filas y si se truncó.
   - **Citas**: las marcas `[1]` son clicables y abren un panel con el manual, página y sección,
     el texto del fragmento y **la imagen de la página del PDF** (ver punto 3).
   - **Aprobación de órdenes (v2)**: el evento `aprobacion_requerida` muestra una tarjeta con la
     orden propuesta (equipo, tipo, prioridad, justificación, `equipo_verificado` y advertencias)
     con botones **Aprobar / Rechazar** y un campo de comentario; llama a `/reanudar` y sigue el
     streaming. En v1, el evento `borrador` muestra la tarjeta con liga a la bandeja.
   - Advertencias de `revision_salida` visibles pero discretas.
   - **Uso por mensaje**: tokens, costo y tiempo (en v2, desglose por nodo).
   - Historial de conversaciones en una barra lateral (en celular, un menú).
   - Respuestas en Markdown (incluidas tablas).
2. **Bandeja de órdenes**: borradores, confirmadas y descartadas, con filtros; confirmar o
   descartar los borradores de v1 (pidiendo el nombre de quien resuelve).
3. **Manuales**: lista, subir PDF, ver páginas, correr OCR (mostrando el costo), reindexar.
4. **Fuentes**: lista de bases, subir SQLite/CSV/Excel, ver esquema y filas de muestra, borrar
   (con confirmación; la de ejemplo no se puede).
5. **Estado**: lo de `/health` (base, IA configurada, índice) en un indicador pequeño en la
   barra superior.

Estados vacíos, de carga y de error cuidados en todas las pantallas (mensajes en español,
reintentar). El error 503 "sin clave" o "sin créditos" debe explicarse claramente.

## 3. Cambios mínimos en el backend

Solo lo que el frontend necesita, con pruebas:

- `GET /v1/manuales/{id}/paginas/{n}/imagen`: PNG de la página (con pymupdf; caché en disco).
- `GET /v1/conversaciones`: lista de conversaciones (id, versión v1/v2, fuente, primera pregunta,
  fecha), paginada.
- **Órdenes pendientes de aprobación de v2** (la limitación que quedó en la fase 5): un endpoint
  que liste las conversaciones pausadas con su orden propuesta, para mostrarlas en la bandeja.
- Si las evals no lo han hecho ya: corrige el **falso aviso de `revision_salida`** cuando la
  fuente es la orden que aprobó la persona (documentado en la fase 5).

## 4. Calidad

- `npm run lint`, `npm run typecheck` (tsc) y `npm run build` sin errores.
- **Pruebas** con Vitest para lo que tiene lógica: el parser de SSE (eventos partidos entre
  chunks, varios eventos en un chunk, errores) y el reductor que arma el mensaje a partir de los
  eventos (texto, citas, SQL, nodos, aprobación).
- **CI**: un job nuevo para `web/` (install, lint, typecheck, test, build) junto al de Python.
- Accesibilidad básica: navegación con teclado, contraste, `aria-live` en la respuesta en
  streaming, y `prefers-reduced-motion` respetado en las animaciones.
- Probado en ancho de celular (~375 px) y de escritorio.

## 5. Cómo se corre

- `docker-compose.yml`: agrega un servicio `web` opcional (perfil) para levantar todo junto.
- En desarrollo: API con `uv run fastapi dev app/main.py` y web con `npm run dev` en `web/`.
- Documenta ambos en la nota de la fase y en el README.

## 6. Dependencias permitidas (frontend)

- `next`, `react`, `react-dom`, `typescript`, `tailwindcss` y lo que traiga `create-next-app`.
- `react-markdown` + `remark-gfm` (respuestas con tablas).
- Un paquete de iconos ligero (por ejemplo `lucide-react`).
- `vitest` para pruebas.
- Nada de librerías de componentes pesadas ni de manejo de estado global; si propones alguna,
  justifícala en el plan.

Backend: ninguna nueva.

## 7. Al terminar

1. ruff y pytest en verde; lint, typecheck, test y build del frontend en verde; CI en verde.
2. Una prueba manual tuya con la API real (2-3 preguntas, incluida una orden aprobada en v2):
   reporta el costo.
3. **Capturas de pantalla** (escritorio y celular) en `docs/img/` para el README.
4. `docs/fase-6-frontend.md`: qué se hizo, decisiones, cómo correrlo y las capturas.
5. Plan general, "Estado actual" y estructura de `CLAUDE.md`, y `docs/prompts/README.md`
   actualizados.
6. Commits pequeños y `git push` a `main`.
7. Resumen: pantallas, dependencias, cambios en el backend, **cada INSERT/UPDATE/DELETE
   agregado**, costo y qué debo probar yo.
