# Operación en modo producción (runbook)

Cómo arrancar, cuidar y recuperar asistente-ia con `docker-compose.prod.yml`, en tu máquina o en un servidor. **No hay nada desplegado en internet:** este modo se probó en local (ver `docs/fase-11-produccion.md`) y el Terraform de AWS está validado pero no aplicado (`infra/terraform/README.md`).

Todos los comandos se corren en la raíz del repo. Para no repetir, `dc` significa:

```bash
docker compose -f docker-compose.prod.yml --env-file .env.prod
```

En PowerShell se puede definir una vez por sesión: `function dc { docker compose -f docker-compose.prod.yml --env-file .env.prod @args }`

## Qué corre

```
navegador / SCADA ──HTTPS 443──▶ caddy ──┬─▶ web:3000  (interfaz, con basic_auth)
                                         └─▶ api:8000  (/v1, /v2: X-API-Key)
                     red "borde"           api ──▶ db:5432   red "datos" (internal)
```

| Servicio | Imagen | Memoria / CPU | Volúmenes |
|---|---|---|---|
| caddy | `caddy:2.11` | 128 MB / 0.5 | `caddy_data` (certificados, CA local), `caddy_config` |
| web | `asistente-ia-web` | 512 MB / 1 | — |
| api | `asistente-ia-api` | 2 GB / 2 (medido ~960 MB) | `datos` (bases y PDFs subidos), `modelos` (~1.4 GB) |
| db | `pgvector/pgvector:pg17` | 1 GB / 1 | `pgdata` |
| phoenix (opcional, `--profile obs`) | `arizephoenix/phoenix` | 1 GB / 1 | `phoenix` |

Solo Caddy publica puertos: 80 y 443, en `PROXY_IP` (127.0.0.1 por defecto). La API, la interfaz y Postgres no se alcanzan desde fuera de Docker.

## Variables y secretos (`.env.prod`)

Copia `.env.prod.example` a `.env.prod`. Está fuera de git (`.gitignore` ignora `.env.*`). Cada servicio recibe **solo** las variables que usa: la interfaz nunca ve la key de Anthropic ni la contraseña de Postgres.

| Variable | Qué es | Cómo generarla |
|---|---|---|
| `DOMINIO` | Nombre de la interfaz | En local: `asistente.localhost`, que resuelve solo a 127.0.0.1 en el navegador |
| `TLS` | `internal` = CA local de Caddy; un correo = Let's Encrypt | `internal` en local |
| `PROXY_IP` | Dónde escucha Caddy | `127.0.0.1` en local, `0.0.0.0` en un servidor |
| `UI_USUARIO` | Usuario del candado | El que quieras |
| `UI_CLAVE_HASH` | Hash bcrypt de la contraseña del candado, **entre comillas simples** | `docker run --rm -it caddy:2.11 caddy hash-password` (la pide dos veces sin mostrarla) |
| `POSTGRES_PASSWORD` | Contraseña de Postgres; solo letras y números, porque va dentro de una URL | `python -c "import secrets; print(secrets.token_hex(32))"` |
| `ANTHROPIC_API_KEY` | Key de Claude | La consola de Anthropic. Conviene una key aparte para producción, con límite de gasto en su workspace |
| `WEB_API_KEY` | Key de la API para la interfaz (lectura, agente, admin) | `scripts.api_keys`, **después** del primer arranque (ver abajo) |
| `WEBHOOK_SECRETO_ENTRANTE` | Secreto HMAC compartido con el SCADA | `python -c "import secrets; print(secrets.token_urlsafe(32))"` |
| `WEBHOOK_SALIDA_URL`, `WEBHOOK_SECRETO_SALIDA` | Notificación saliente (opcional) | Otro `token_urlsafe(32)`, distinto del entrante |
| Topes: `AGENTE_PRESUPUESTO_USD`, `GRAFO_PRESUPUESTO_USD`, `ALARMA_PRESUPUESTO_USD`, `ALARMA_MAX_EVENTOS_IA_DIA`, `LIMITE_AGENTE_*` | Gasto máximo por pregunta y por alarma, alarmas con IA por día y rate limit | Los valores del ejemplo |
| `IMAGEN_API`, `IMAGEN_WEB` | Vacías = se construyen aquí; en un servidor, `ghcr.io/diegoe6/asistente-ia-api:<sha>` | El SHA de un commit publicado |

Los valores con `$` (el hash bcrypt) van entre comillas simples para que compose no los interprete: `UI_CLAVE_HASH='$2a$14$...'`.

El tope de gasto real es el **límite del workspace en la consola de Anthropic**. Los topes de la app (por pregunta y por alarma) y el rate limit son una segunda barrera.

## Primera vez

1. Crea `.env.prod` con todo **menos** `WEB_API_KEY`.
2. Construye y levanta:
   ```bash
   dc up -d --build
   ```
   La primera vez, la API descarga los modelos de embeddings (~1.4 GB) antes de abrir el puerto. Su healthcheck da hasta 10 minutos. Para seguir el avance: `dc logs -f api`.
3. Crea la key de la interfaz. Se muestra **una sola vez**:
   ```bash
   dc exec api python -m scripts.api_keys crear --nombre interfaz-web --permisos lectura,agente,admin
   ```
4. Pégala en `.env.prod` como `WEB_API_KEY=aia_...` y recrea la interfaz: `dc up -d web`.
5. Comprueba que todo quedó cerrado:
   ```bash
   uv run python -m scripts.verificar_prod --usuario <UI_USUARIO>   # pide la contraseña
   ```
6. Abre `https://asistente.localhost`. El navegador avisa que el certificado no es de confianza porque lo firmó la CA local de Caddy. Para quitar el aviso, importa esa CA en Windows:
   ```powershell
   docker compose -f docker-compose.prod.yml --env-file .env.prod cp caddy:/data/caddy/pki/authorities/local/root.crt caddy-root.crt
   Import-Certificate -FilePath caddy-root.crt -CertStoreLocation Cert:\CurrentUser\Root
   ```
   Para quitarla después: `certmgr.msc` → Entidades de certificación raíz de confianza → "Caddy Local Authority".

## Día a día

| Qué | Comando |
|---|---|
| Estado y salud | `dc ps`; las columnas STATUS dicen `healthy` |
| Logs (JSON) | `dc logs -f api`, `dc logs caddy` |
| Apagar | `dc down`; los volúmenes se quedan |
| Actualizar a otro commit | `git pull` y luego `dc up -d --build` (en un servidor, cambia `IMAGEN_*` y `dc pull && dc up -d --no-build`) |
| Retención de bitácora y checkpoints | `dc exec api python -m scripts.retencion --simular`, y sin `--simular` para borrar |
| Ver trazas | `dc --profile obs up -d phoenix`, `OTEL_EXPORTER_OTLP_ENDPOINT=http://phoenix:6006` en `.env.prod`, `dc up -d api` y abre http://127.0.0.1:6006 |

Apagado ordenado: `dc stop` manda SIGTERM. La API deja de tomar alarmas nuevas, espera hasta 20 s a la que está diagnosticando, escribe la bitácora pendiente y manda las trazas; compose espera 30 s antes de matarla. Una alarma que se quedó a medias pasa a `error` al arrancar. Las que no se tomaron siguen en `recibido` y se procesan al volver.

## Respaldo y restauración

**Respaldo** (con todo levantado; solo lee):

```bash
uv run python -m scripts.respaldo          # respaldos/AAAAMMDD-HHMMSS/
```

Deja en la carpeta:
- `base.dump`: `pg_dump -Fc`.
- `datos.tar.gz`: las bases y PDFs subidos.
- `manifiesto.json`: fecha y filas por tabla.

La carpeta `respaldos/` está fuera de git. Cópiala a otro disco o a la nube: un respaldo en la misma máquina no protege de perderla.

**Probar un respaldo** (recomendado cada vez). Lo restaura en una base nueva, compara las filas con el manifiesto y la borra. No toca producción:

```bash
uv run python -m scripts.restaurar respaldos/AAAAMMDD-HHMMSS --borrar-al-final
```

**Recuperar producción** (destructivo). Detiene api y web, reemplaza la base `asistente` y los archivos subidos, y vuelve a levantar. Pide escribir `reemplazar`:

```bash
uv run python -m scripts.restaurar respaldos/AAAAMMDD-HHMMSS --reemplazar
```

## Rotación de secretos

| Secreto | Cómo rotarlo |
|---|---|
| API key de la interfaz | 1. Crea una nueva (`scripts.api_keys crear ...`).<br>2. Cámbiala en `.env.prod` y haz `dc up -d web`.<br>3. Revoca la vieja: `dc exec api python -m scripts.api_keys revocar <prefijo>`. Los prefijos salen con `... listar`.<br>Sin corte. |
| API key de un integrador (SCADA, MCP) | Igual: crea la nueva, que el integrador la cambie y revoca la vieja. |
| Contraseña del candado | Genera un hash nuevo, cambia `UI_CLAVE_HASH` y haz `dc up -d caddy`. |
| `WEBHOOK_SECRETO_ENTRANTE` | Hay un solo secreto, así que el SCADA y la API cambian **juntos**. Durante el cambio, las alarmas firmadas con el viejo dan 401 y el SCADA debe reintentarlas. Hazlo en una ventana tranquila: cambia `.env.prod`, haz `dc up -d api` y actualiza el SCADA enseguida. |
| `WEBHOOK_SECRETO_SALIDA` | Primero actualiza el receptor para que acepte el nuevo (si puede, ambos un rato). Luego cámbialo aquí y haz `dc up -d api`. Las entregas que fallen se reintentan solas y se pueden reintentar desde la página Eventos. |
| `ANTHROPIC_API_KEY` | Crea la nueva en la consola, cámbiala, haz `dc up -d api` y borra la vieja en la consola. |
| `POSTGRES_PASSWORD` | Cambiarla en `.env.prod` **no basta**: Postgres solo la lee al crear el volumen. Primero `dc exec db psql -U asistente -c "ALTER USER asistente PASSWORD 'nueva'"`, luego cámbiala en `.env.prod` y `dc up -d api`. |

## Si algo falla

1. **`dc ps`**: ¿qué servicio no está `healthy`?
2. **Salud de la API** desde dentro (no se expone hacia afuera):
   ```bash
   dc exec api python -c "import urllib.request; print(urllib.request.urlopen('http://127.0.0.1:8000/health').read().decode())"
   ```
   `database: sin conexión` apunta a Postgres. `ia: sin clave` significa que falta `ANTHROPIC_API_KEY`. Si `indice` reporta manuales sin indexar, faltan los modelos (revisa el volumen `modelos` y la salida a internet).
3. **Seguir una petición.** Toda respuesta de la API trae el header `X-Trace-Id`, y Caddy lo deja en su access log. Con ese id:
   ```bash
   dc logs api | findstr <trace_id>        # PowerShell; en bash: grep
   ```
   El mismo id está en la bitácora (página Métricas) y en Phoenix.
4. **Errores típicos:**
   - **401 en la interfaz al usar el chat:** falta `WEB_API_KEY` o la key fue revocada.
   - **502 en la interfaz:** la web todavía no arranca (espera a la API).
   - **Error de certificado:** importa la CA local (ver "Primera vez").
   - **`falta X en .env.prod`:** compose no arranca sin las variables obligatorias.
5. **Métricas:** la página Métricas muestra el gasto, la latencia y los errores por endpoint, con el costo de cada llamada.

## Checklist de seguridad

- [ ] `.env.prod` existe solo en la máquina, fuera de git, y nadie más lo lee.
- [ ] La contraseña del candado es larga y única; en `.env.prod` solo está su hash.
- [ ] `REQUIERE_API_KEY=true` (fijo en el compose) y `scripts.verificar_prod` pasa completo.
- [ ] La key de Anthropic es exclusiva de producción y su workspace tiene límite de gasto.
- [ ] Postgres, la API (8000) y la interfaz (3000) no responden fuera de Docker.
- [ ] En un servidor: `cidrs_permitidos` limitado a tu IP; sin SSH (SSM); IMDSv2; disco cifrado.
- [ ] Respaldos con prueba de restauración reciente, copiados fuera de la máquina.
- [ ] Las keys que ya no se usan están revocadas (`scripts.api_keys listar`).
- [ ] Revisas el reporte de Trivy del workflow *Imágenes* y reconstruyes cuando hay parches.
- [ ] Los secretos de webhook son distintos entre sí y se rotan si alguien deja el proyecto.
