# Fase 11 — Listo para producción (sin deploy público)

Lee antes: `CLAUDE.md`, `docs/00-plan-general.md` y las notas de las fases 0, 6, 8 y 10.

**Primero preséntame el plan y espera mi "adelante"** (ver "Flujo de trabajo" en CLAUDE.md).

## Decisión

**No se publica en internet** (sin costo de servidor y sin riesgo de que otros gasten la API).
En su lugar, el proyecto queda **listo para producción y probado en mi máquina**: imágenes de
producción, configuración endurecida, CI/CD que publica imágenes, e infraestructura como código
**validada pero no aplicada**. Todo debe decir con honestidad qué se probó y qué no.

## 1. Imágenes de producción

- **API**: Dockerfile multi-stage, usuario sin privilegios (no root), solo dependencias de
  producción, `HEALTHCHECK`, apagado ordenado (que se vacíen las colas de bitácora y eventos).
  El modelo de embeddings no va dentro de la imagen: se descarga a un volumen la primera vez.
- **Web**: imagen `standalone` de Next con usuario sin privilegios.
- Escaneo de vulnerabilidades de ambas imágenes en el CI (por ejemplo Trivy) que reporte sin
  bloquear por ahora; documenta los hallazgos.
- Reporta el tamaño final de cada imagen.

## 2. `docker-compose.prod.yml` (corre en mi máquina como si fuera producción)

- Servicios: db, api, web y un **reverse proxy con HTTPS** (Caddy, con certificado local para
  `localhost` o un dominio de prueba) como única entrada; la API y Postgres **no** se publican
  hacia afuera.
- `REQUIERE_API_KEY=true`, la interfaz con su key del lado servidor (fase 10), rate limit y
  topes de gasto activos.
- **Acceso a la interfaz**: algún candado sencillo para que nadie más pueda usarla si alguien
  llegara a exponerla (por ejemplo, autenticación básica en el proxy o un login mínimo). Propón y
  justifica.
- Headers de seguridad en el proxy (HSTS, CSP razonable, `X-Content-Type-Options`, etc.).
- Secretos por archivo `.env.prod` (fuera de git) con un `.env.prod.example` documentado.
- Límites de memoria y CPU por servicio, adecuados a mi Docker (~7 GB).
- **Respaldo y restauración** de Postgres: script que hace `pg_dump` y otro que restaura; prueba
  que un respaldo se restaura en una base vacía.
- Logs en JSON con el trace id (fase 8).

**Prueba real**: levantar todo con `docker compose -f docker-compose.prod.yml up`, abrir la
interfaz por HTTPS, hacer 1-2 preguntas (costo ≤ $0.02) y una alarma simulada, y comprobar que:
sin key la API responde 401, la API y Postgres no responden directo desde afuera del proxy, y
los headers de seguridad están presentes.

## 3. CI/CD

- Workflow que, en cada push a `main` con el CI en verde, construye las dos imágenes y las publica
  en **GitHub Container Registry** (gratis para repos públicos) con tag de commit y `latest`.
- Revisa que el workflow no exponga secretos y use permisos mínimos.

## 4. Infraestructura como código (validada, no aplicada)

- Terraform para **AWS** (lo que más piden las vacantes): una instancia con Docker que corre el
  `docker-compose.prod.yml`, red y grupo de seguridad mínimos (solo 443/80 hacia el proxy),
  secretos en Parameter Store/Secrets Manager y un rol para GitHub Actions con **federación de
  identidades (OIDC)** en lugar de claves guardadas.
- En el CI: `terraform fmt -check` y `terraform validate` (sin credenciales, sin `plan`/`apply`).
- Documenta: qué crearía, costo mensual estimado (verificado), cómo aplicarlo si algún día quiero
  y cómo destruirlo. Deja claro en el README que **no está desplegado**.

## 5. Documentación operativa

`docs/operacion.md` (runbook): cómo arrancar en modo producción, variables y secretos, respaldo y
restauración, rotación de API keys y secretos de webhook, qué revisar si algo falla (health,
logs, métricas, Phoenix), y una checklist de seguridad.

## 6. Dependencias permitidas

Ninguna nueva en la app. En infraestructura y CI: Caddy (imagen), Trivy (action), Terraform (CLI
en el CI). Justifica cualquier otra.

## 7. Al terminar

1. ruff, pytest y lo de `web/` en verde; CI en verde (incluidos los jobs nuevos).
2. Reporte de la prueba real del compose de producción (qué se comprobó y cómo), tamaños de
   imagen, hallazgos de Trivy y el costo de la API (tope **$0.05**).
3. `docs/fase-11-produccion.md` y `docs/operacion.md`.
4. Plan general (fase 11 renombrada a "Listo para producción"), "Estado actual" de `CLAUDE.md` y
   `docs/prompts/README.md` actualizados.
5. Commits pequeños y `git push` a `main`.
6. Resumen: archivos, imágenes, **cada INSERT/UPDATE/DELETE agregado**, lo que debo agregar a
   `.env.prod` y qué debo probar yo.
