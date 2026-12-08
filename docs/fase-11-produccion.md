# Fase 11 — Listo para producción (sin deploy público)

**Decisión:** el proyecto **no se publica en internet**, para no pagar servidor y para que nadie más gaste la API. En su lugar queda listo para producción y probado en local:

- imágenes de producción;
- `docker-compose.prod.yml` con HTTPS y candados;
- CI/CD que publica imágenes en GHCR;
- Terraform de AWS **validado, no aplicado**.

Esta nota dice qué se probó de verdad y qué no.

La operación del día a día (arranque, secretos, respaldos, rotación, fallas) está en [operacion.md](operacion.md).

## Qué se hizo

| Pieza | Archivos |
|---|---|
| Imagen de la API | [Dockerfile](../Dockerfile), [.dockerignore](../.dockerignore) |
| Imagen de la web | [web/Dockerfile](../web/Dockerfile), `poweredByHeader: false` en `web/next.config.ts` |
| Logs JSON con trace id | `app/observability/logs.py` (`LOG_FORMATO=json`) |
| Apagado ordenado | `app/integrations/worker.py` (`INTEGRACIONES_APAGADO_S`) |
| Compose de producción | [docker-compose.prod.yml](../docker-compose.prod.yml), [deploy/Caddyfile](../deploy/Caddyfile), [.env.prod.example](../.env.prod.example) |
| Respaldo, restauración y verificación | `scripts/respaldo.py`, `scripts/restaurar.py`, `scripts/verificar_prod.py` |
| CI/CD | `.github/workflows/imagenes.yml`, job `terraform` en `ci.yml`, `deploy.yml` (**no probado**) |
| Terraform de AWS | [infra/terraform/](../infra/terraform/README.md) |
| Runbook | [operacion.md](operacion.md) |

## 1. Imágenes

**API, multi-stage**

- La etapa `build` usa `uv` (versión fija 0.13.12) para instalar **solo dependencias de producción** (`--no-dev`).
- La etapa final lleva:
  - Python slim con parches de Debian;
  - el `.venv` y el código;
  - la planta y los manuales de ejemplo;
  - dos scripts de operación: `api_keys` y `retencion`.
- Corre con el usuario `app` (uid 10001, sin shell).
- `HEALTHCHECK` contra `/health`, con `start-period` de 10 min por la primera descarga de modelos.
- Uvicorn corre en forma exec (es el PID 1) con `--timeout-graceful-shutdown 20` y sin access log, que lo escribe Caddy.
- **Los modelos de embeddings no van en la imagen.** Se descargan al volumen `modelos` (~1.4 GB) la primera vez.

**Web**

- Next `standalone` con el usuario `node` y `HEALTHCHECK` con `wget`.
- Se quitan npm y corepack de la imagen final: el servidor no los usa y traían todas las vulnerabilidades que reportaba Trivy.

**Tamaños medidos**

| Imagen | `docker image ls` | Detalle |
|---|---|---|
| `asistente-ia-api` | 1 GB | Base Python slim ~125 MB + `.venv` 602 MB (pymupdf 116, onnxruntime 78, numpy 66, anthropic 38…) + parches 13 MB. El bytecode precompilado suma ~100 MB pero evita escribir `.pyc` en un contenedor de solo lectura |
| `asistente-ia-web` | 333 MB | Node 22 Alpine + standalone de Next (66 MB) |
| Volumen `modelos` | 1.4 GB | jina-embeddings-v2-base-es + bge-reranker-v2-m3 (ONNX) |

**Apagado ordenado:** con `docker compose stop`, el hilo de alarmas deja de tomar eventos y espera hasta 20 s al que está en curso. Luego el lifespan vacía la bitácora y manda las trazas. Compose da 30 s (`stop_grace_period`).

## 2. `docker-compose.prod.yml`

```
navegador / SCADA ──HTTPS 443──▶ caddy ──┬─▶ web:3000  (interfaz, basic_auth)
                                         └─▶ api:8000  (/v1, /v2 con X-API-Key)
                     red "borde"           api ──▶ db:5432   red "datos" (internal: true)
```

**Una sola entrada**

- Solo Caddy publica puertos: 80 y 443, en `127.0.0.1` por defecto.
- Postgres vive en una red `internal`: sin salida a internet y fuera del alcance de caddy y web.
- `/docs`, `/health`, `/openapi.json` y `/mcp` responden 404 hacia afuera.

**Candado de la interfaz: `basic_auth` de Caddy con hash bcrypt.** Se eligió sobre un login en Next porque:

- no agrega código ni sesiones;
- viaja dentro de HTTPS;
- el navegador lo reenvía solo en las llamadas `/api/*` del mismo origen.

Límites: no tiene "cerrar sesión" ni bloqueo por intentos. Quien pasa el candado usa la interfaz con los permisos de su key (lectura, agente, admin), igual que en local.

**API**

- `REQUIERE_API_KEY=true`.
- La key de la interfaz vive en el servidor de Next (fase 10).
- Rate limit y topes de gasto explícitos en el compose.

**Headers que pone Caddy**

- HSTS, CSP, `X-Content-Type-Options`, `X-Frame-Options: DENY`, `Referrer-Policy`, `Permissions-Policy` y `Cross-Origin-Opener-Policy`.
- Quita `Server` y `X-Powered-By`.
- Van en un snippet que se importa también en `handle_errors`: sin eso, Caddy no los pone en el 401 del candado. La prueba real lo detectó.

**CSP**

- Lleva `script-src 'self' 'unsafe-inline'` porque Next mete scripts inline para hidratar la página.
- La versión estricta (nonce por petición desde `proxy.ts`) obliga a renderizar todo dinámico y desactiva el prerender de `cacheComponents`.
- Lo demás queda cerrado: `default-src 'self'`, `connect-src 'self'`, `frame-ancestors 'none'`, `object-src 'none'`.

**Endurecimiento**

- api, web y caddy: `read_only: true` con tmpfs en `/tmp`, `cap_drop: [ALL]` (caddy solo recupera `NET_BIND_SERVICE`) y `no-new-privileges`.
- Logs de Docker con rotación de 5 archivos de 10 MB.

**Secretos y variables**

- Van en `.env.prod`, fuera de git, y se pasan con `--env-file`.
- Cada servicio recibe solo sus variables con `${VAR}`. Las obligatorias usan `${VAR:?...}` y compose no arranca sin ellas.

**Límites de recursos** (Docker de ~7.6 GB):

| Servicio | Límite | Medido durante una pregunta |
|---|---|---|
| api | 2 GB / 2 CPU | ~960 MB con los dos modelos cargados |
| db | 1 GB / 1 CPU | ~65 MB |
| web | 512 MB / 1 CPU | ~35 MB |
| caddy | 128 MB / 0.5 CPU | ~14 MB |

El límite de la API empezó en 3 GB y se bajó a 2 GB con lo medido. Eso deja el doble de margen y confirma que **t3.medium (4 GB)** alcanza en AWS.

**Logs en JSON:** cada línea de la API trae `ts`, `nivel`, `logger`, `mensaje` y, dentro de una petición o de una alarma, `trace_id` y `endpoint`. El access log de Caddy también es JSON e incluye el header `X-Trace-Id` de la respuesta. Antes de escribirlo, Caddy borra `X-API-Key` y `X-Firma`.

## 3. Prueba real en local (2026-12-08)

`docker compose -f docker-compose.prod.yml --env-file .env.prod up -d --build`. Antes, el volumen `modelos` se sembró con la caché local para no descargar 1.4 GB otra vez.

| Qué | Cómo | Resultado |
|---|---|---|
| Interfaz sin contraseña | `scripts.verificar_prod` | **401** con `WWW-Authenticate: Basic` |
| Headers de seguridad | Igual, en la interfaz y en la API | Completos. En el primer intento **faltaban en el 401**; se arregló con `handle_errors` |
| API sin key | `GET /v1/fuentes` | **401** |
| `/docs`, `/health`, `/openapi.json` | Igual | **404** |
| HTTP → HTTPS | `GET http://…/` | **308** a `https://` |
| API, interfaz y Postgres desde la máquina | Conexión TCP a 8000 / 3000 / 5432 | 8000 y 3000 cerrados. El 5432 respondía, pero era el **Postgres de desarrollo** (`asistente-ia-db-1`); se agregó la revisión "solo caddy publica puertos" en el compose de producción, que pasa |
| Red interna | `wget db:5432` desde caddy y desde web | No resuelve el nombre (red `internal`) |
| Pregunta por HTTPS | `POST /v1/agente` por Caddy, con key temporal | **200**, SSE en stream: primer byte a 0.07 s, total 8.7 s. Respuesta: 40 fallas E-214 de EX-03 con la SQL y citas al manual HX-90. **$0.002585** |
| Segunda pregunta | Lubricación del 6316-C3 | 200, **$0.00113** |
| Alarma firmada por el proxy | `simular_alarma --url https://asistente.localhost --env-file .env.prod` | 202 → `borrador_creado`, **$0.00245** |
| Seguridad del webhook por el proxy | `--escenario todos` | Firma inválida 401, timestamp viejo 401, payload inválido 422, inyección 422, duplicado 202 y luego 200. Sin key: 401 antes de revisar la firma |
| Apagado ordenado | Alarma y `docker compose stop api` 0.5 s después | La API esperó **9.6 s** a que terminara el diagnóstico (`borrador_creado`), luego "Hilo de integraciones detenido" y "Application shutdown complete" |
| Logs JSON | `docker compose logs api` | Una línea JSON por evento, con `trace_id` y `endpoint: alarma` en el diagnóstico |
| Respaldo | `scripts.respaldo` | `base.dump` 259 KB, `datos.tar.gz` 118 KB, 19 tablas y 151 filas |
| Restauración en base vacía | `scripts.restaurar … --borrar-al-final` | Las 19 tablas y 151 filas coinciden; la base de prueba se borró |
| Recuperación de producción | `scripts.restaurar … --reemplazar --si` | Base y archivos reemplazados; todo vuelve a `healthy` con sus eventos, borradores y keys |
| Interfaz en el navegador | Chrome/Edge en `https://asistente.localhost` con el candado | Lo prueba el usuario (ver "Qué falta probar") |

Detalles de Windows que aparecieron en la prueba:

- Windows **no resuelve `asistente.localhost` fuera del navegador**: Python y curl fallan. Por eso:
  - `verificar_prod` se conecta a 127.0.0.1 presentando el nombre por SNI;
  - las pruebas con curl usaron `--resolve`;
  - la alarma se mandó con un envoltorio de prueba que resuelve ese nombre a 127.0.0.1 y que no entra al repo.
- Schannel, el TLS de curl en Windows, no puede revisar la revocación de la CA local de Caddy; se usó `--ssl-no-revoke`.

**Costo de la API en la prueba:** 14 llamadas, **$0.010142** según la bitácora de producción (preguntas $0.003715, alarmas $0.006427). El tope era $0.05.

## 4. CI/CD

**Workflow `Imágenes`**

- Se dispara con `workflow_run` cuando el CI termina en verde en un push a `main`; también se puede correr a mano.
- Hace checkout del **SHA exacto** que pasó el CI.
- Construye las dos imágenes, las escanea con Trivy y las publica en GHCR con dos tags: el SHA completo y `latest`.
- Permisos del job: `contents: read` y `packages: write`.
- Login con el `GITHUB_TOKEN` temporal, sin secretos propios.
- `persist-credentials: false` en el checkout.
- Trivy fijado por SHA completo, no por tag. Docker se usa por CLI, sin actions extra.

**Imágenes publicadas**

- `ghcr.io/diegoe6/asistente-ia-api:0dbab76ef681d5bc3a781bf7116eee3243da600f` y `…-web:…`.
- Son públicas: al venir de un repo público con la etiqueta `org.opencontainers.image.source`, las heredaron.

**Primera publicación**

- El primer push de la imagen web respondió `denied` y el reintento del job pasó sin cambios. Pasó la primera vez que se creaba ese paquete en GHCR.
- Ojo: un reintento **reconstruye**. El tag del SHA fija el **código**, no los bytes exactos del build: el digest de la API cambió entre los dos intentos.
- Para fijar los bytes se despliega por digest (`imagen@sha256:…`). Queda como mejora.

**`ci.yml`:** nuevo job `terraform` con `fmt -check -recursive`, `init -backend=false` y `validate`. No usa credenciales y no corre `plan` ni `apply`.

**`deploy.yml`, marcado NO PROBADO:**

- Es manual y recibe `image_tag`, que se valida como SHA de 40 caracteres y se comprueba que exista en GHCR.
- Usa OIDC con `aws-actions/configure-aws-credentials` fijada por SHA.
- Por SSM baja a la instancia el compose y el Caddyfile **de ese mismo commit** y las imágenes de ese SHA, y luego corre `pull` y `up -d`.
- Si no existen las variables `AWS_ROLE_ARN`, `AWS_REGION` y `AWS_INSTANCE_ID`, avisa y no hace nada.

### Trivy (HIGH y CRITICAL)

| Objetivo | Antes | Después | Qué se hizo |
|---|---|---|---|
| Imagen web | 33, uno CRITICAL (`cross-spawn`, `brace-expansion`, `picomatch`, `pacote`…), todos en `/usr/local/lib/node_modules` (npm y corepack de la imagen base) | **0** | Se quitan npm y corepack de la etapa final y se aplica `apk upgrade` |
| Imagen API, sistema (Debian 13) | 54, ninguno CRITICAL; 7 con parche (openssl, libzstd) | **47, ninguno CRITICAL, 0 con parche** | `apt-get upgrade` en la etapa final. Los 47 restantes no tienen versión corregida en Debian; se resuelven reconstruyendo cuando salga el parche (el workflow reconstruye en cada push) |
| Imagen API, paquetes de Python | 0 | **0** | — |
| Configuración (Dockerfiles, compose, Terraform) | 1 CRITICAL: AWS-0104, salida del security group a 0.0.0.0/0 en todos los puertos | 1 (aceptado) | La salida se limitó a **443/tcp**. El destino sigue en 0.0.0.0/0 porque Anthropic, GHCR, Hugging Face y las APIs de AWS viven detrás de CDNs con IPs cambiantes; acotarlo exigiría un proxy de salida o endpoints de VPC (con costo) |

Trivy reporta y no bloquea (`exit-code: 0`). Los reportes quedan en el resumen del job y como artifact `trivy`.

## 5. Terraform de AWS (validado, no aplicado)

El detalle de qué crea, cómo aplicarlo y cómo destruirlo está en [infra/terraform/README.md](../infra/terraform/README.md). Resumen:

**Red y acceso**

- VPC con una subred pública, sin NAT.
- Security group con entrada **solo 80/443 desde `cidrs_permitidos`**. La variable es **obligatoria y sin valor por defecto**, así que nunca queda abierto a todo internet por accidente.
- Sin SSH: se administra por SSM.

**Instancia y despliegue**

- EC2 t3.medium con IMDSv2 obligatorio (hop limit 1: los contenedores no alcanzan las credenciales del rol) y disco gp3 cifrado.
- IP elástica.
- `image_tag` obligatorio con el SHA de 40 caracteres: el user_data y el deploy usan **imágenes fijadas por SHA, nunca `latest`**.

**Secretos:** SecureString en Parameter Store. Terraform crea el parámetro con un valor de relleno y `ignore_changes`, así que el valor real nunca pasa por el estado.

**OIDC:** el rol para GitHub solo acepta tokens con `aud=sts.amazonaws.com` y `sub=repo:DiegoE6/asistente-ia:ref:refs/heads/main`, y solo puede mandar `AWS-RunShellScript` a esa instancia.

**Costo estimado si se aplicara** (us-east-1, on-demand, verificado el 2026-12-07):

| Recurso | USD/mes |
|---|---|
| t3.medium | 30.37 |
| gp3 30 GB | 2.40 |
| IPv4 pública | 3.65 |
| Resto | 0 |
| **Total** | **≈ $36.4** |

No incluye dominio ni la API de Anthropic.

**Verificación:** `terraform fmt -check` y `validate` pasan en local (imagen `hashicorp/terraform:1.17.3`) y en el CI. El provider `hashicorp/aws` 6.75.0 está fijado en `.terraform.lock.hcl`.

## Decisiones

- **basic_auth en vez de login propio:** sin código nuevo, sin sesiones ni CSRF, y suficiente para una app de un usuario.
- **`asistente.localhost`:** resuelve a 127.0.0.1 en el navegador sin tocar `hosts`, y el HSTS no contamina `localhost:3000`, el de desarrollo.
- **Key de la interfaz a mano con `scripts.api_keys`:** todas las keys siguen el mismo camino (hash, permisos, revocación) y la app no gana un INSERT al arrancar.
- **Un solo proceso de Uvicorn:** el hilo de alarmas y la cola de la bitácora son únicos por proceso. Con más carga, primero subiría CPU; repartir en varios procesos implica mover el worker a su propio contenedor.
- **Respaldo con tar del volumen de datos además de `pg_dump`:** la base guarda rutas a los SQLite y PDFs subidos; sin ellos, la restauración queda rota.
- **Restaurar en una base nueva por defecto:** reemplazar producción exige `--reemplazar` y escribir la palabra.
- **Parameter Store en vez de Secrets Manager:** los parámetros estándar no cuestan; Secrets Manager cobra $0.40 por secreto al mes y la rotación automática no hace falta aquí.

## Cada INSERT/UPDATE/DELETE

- **Código de la app:** ninguno nuevo.
- **Scripts de operación, que corre una persona:**
  - `scripts/restaurar.py`, modo prueba: `CREATE DATABASE` de una base **nueva** con otro nombre, `pg_restore` dentro de ella y `DROP DATABASE` de esa misma base con `--borrar-al-final`. Se niega a usar el nombre `asistente`.
  - `scripts/restaurar.py --reemplazar`: `DROP DATABASE asistente WITH (FORCE)`, `CREATE DATABASE` y `pg_restore`, y además borra y desempaca el volumen de datos. Pide confirmación.
  - `scripts/respaldo.py` y `scripts/verificar_prod.py` solo leen.
- **Durante la prueba (código existente):**
  - INSERT en `api_keys` (key de la interfaz y key temporal) y UPDATE de `revocada_en` y `ultimo_uso_en`.
  - Conversaciones, mensajes y bitácora de las 2 preguntas.
  - Eventos, borradores y entregas de las alarmas.
  - `limites_tasa` del rate limit.

## Dependencias

- **App:** ninguna nueva.
- **Infraestructura y CI** (permitidas por la fase): imagen `caddy:2.11`, `aquasecurity/trivy-action` (y `aquasec/trivy` para el escaneo local), `hashicorp/setup-terraform`, imagen `hashicorp/terraform` y provider `hashicorp/aws`.
- **Justificada:** `aws-actions/configure-aws-credentials`, solo en `deploy.yml`. Es la action oficial de AWS para OIDC; hacerlo a mano con `aws sts assume-role-with-web-identity` es más código y más fácil de equivocar. Está fijada por SHA.

## Qué falta probar (honestidad)

- **Nunca se aplicó Terraform ni se corrió `deploy.yml`**, así que tampoco el user_data, Let's Encrypt real, OIDC real ni SSM.
- La interfaz en el navegador con el candado la prueba el usuario. Desde scripts se probaron el 401, los headers y la API por el proxy.
- El arreglo de los headers en el 401 se verificó con `verificar_prod`. La CSP se revisa en el navegador: si algo de la interfaz no carga, la consola de DevTools dice qué directiva lo bloqueó.
- No hay respaldos automáticos fuera de la máquina ni alta disponibilidad (ver el README de Terraform).

## Cómo probarlo

```powershell
Copy-Item .env.prod.example .env.prod      # y llénalo (docs/operacion.md)
docker compose -f docker-compose.prod.yml --env-file .env.prod up -d --build
docker compose -f docker-compose.prod.yml --env-file .env.prod exec api python -m scripts.api_keys crear --nombre interfaz-web --permisos lectura,agente,admin
# pega la key en WEB_API_KEY y:
docker compose -f docker-compose.prod.yml --env-file .env.prod up -d web
uv run python -m scripts.verificar_prod --usuario <tu usuario>
uv run python -m scripts.respaldo
uv run python -m scripts.restaurar respaldos/<carpeta> --borrar-al-final
```

Luego abre `https://asistente.localhost` en Chrome o Edge.
