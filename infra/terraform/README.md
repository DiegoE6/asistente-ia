# Terraform de AWS: validado, **no aplicado**

> **El proyecto no está desplegado.** Esta carpeta describe cómo correría en AWS y el CI comprueba
> que es válida (`terraform fmt -check` y `terraform validate`, sin credenciales). Nunca se ha
> corrido `plan` ni `apply` contra una cuenta real.

## Qué crearía

| Recurso | Para qué |
|---|---|
| VPC `10.20.0.0/16` + 1 subred pública + internet gateway | Red mínima, **sin NAT Gateway** (se ahorra ~$32/mes) |
| Security group | Entrada **solo 80 y 443** (tcp y 443/udp para HTTP/3) desde `cidrs_permitidos`; salida solo 443/tcp. **Sin SSH** |
| EC2 `t3.medium` (Amazon Linux 2023) | Docker + `docker-compose.prod.yml` con las imágenes de GHCR fijadas por SHA (`image_tag`) |
| Disco gp3 de 30 GB cifrado, IMDSv2 obligatorio | Imágenes, modelos, Postgres y respaldos |
| IP elástica | Dirección fija para el registro DNS del dominio |
| 8 parámetros SecureString en Parameter Store (`/asistente-ia/prod/*`) | Los secretos de `.env.prod`. Terraform solo crea el parámetro: el valor real nunca pasa por el estado |
| Rol de la instancia | SSM Session Manager (en vez de SSH) y leer **solo** sus parámetros |
| Proveedor OIDC de GitHub + rol `asistente-ia-github-deploy` | `deploy.yml` asume el rol con un token de GitHub de corta vida, **solo desde `main` de este repo**; únicamente puede mandar `AWS-RunShellScript` a esta instancia |

El primer arranque (`user_data.sh.tftpl`) hace lo siguiente:
1. Instala Docker y el plugin compose, con versión fija y verificación SHA-256.
2. Agrega 2 GB de swap.
3. Escribe el compose y el Caddyfile del commit aplicado.
4. Arma `/opt/asistente/.env.prod` (chmod 600) desde Parameter Store.
5. Hace `docker compose pull` y `up -d --no-build`.

## Costo mensual estimado (us-east-1, on-demand, 730 h)

| Recurso | Precio | USD/mes |
|---|---|---|
| EC2 t3.medium (Linux) | $0.0416/h | 30.37 |
| EBS gp3 30 GB | $0.08/GB-mes | 2.40 |
| IPv4 pública (IP elástica asociada) | $0.005/h | 3.65 |
| Parameter Store estándar, IAM, OIDC, VPC sin NAT, SG | gratis | 0 |
| Transferencia de salida (primeros 100 GB/mes) | gratis | 0 |
| **Total** | | **≈ $36.4/mes** |

No incluye:
- El dominio.
- Route 53, si lo usas: $0.50/mes por zona.
- La API de Anthropic, que se limita aparte con los topes de la app y el límite del workspace.

El free tier no se considera: t3.medium no entra y las 750 h de IPv4 gratis solo aplican el primer año. Precios verificados el 2026-12-07 en las páginas de AWS ([EC2 on-demand](https://aws.amazon.com/ec2/pricing/on-demand/), [EBS](https://aws.amazon.com/ebs/pricing), [IPv4 pública](https://aws.amazon.com/blogs/aws/new-aws-public-ipv4-address-charge-public-ip-insights/)).

## Cómo aplicarlo (si algún día se quiere)

Requisitos: una cuenta de AWS con un usuario administrador, la AWS CLI configurada, Terraform ≥ 1.10, un dominio y las imágenes publicadas en GHCR como **públicas** (GitHub → Packages → asistente-ia-api y asistente-ia-web → Package settings → Change visibility).

1. **Variables.** Copia `terraform.tfvars.example` a `terraform.tfvars` (está fuera de git) y llénalo.
   - `cidrs_permitidos` **no tiene valor por defecto** a propósito: sin él, Terraform no corre y nunca queda abierto a todo internet por accidente.
   - Tu IP pública: `curl -s https://checkip.amazonaws.com` → `cidrs_permitidos = ["TU.IP.PUB.LICA/32"]`. Si tu IP cambia, actualízala y vuelve a aplicar.
   - Abrir a todos (`["0.0.0.0/0"]`) es posible, pero tiene que escribirse a mano.
   - `image_tag` es el SHA completo de un commit cuyas imágenes ya publicó el workflow *Imágenes*.
2. **Revisar y aplicar:**
   ```bash
   cd infra/terraform
   terraform init
   terraform plan -out plan.tfplan      # revisa qué va a crear
   terraform apply plan.tfplan
   ```
3. **DNS.** Crea un registro A de `dominio` que apunte a la salida `ip_publica`.
4. **Secretos.** Cada uno se carga así (genera los valores como en `docs/operacion.md`):
   ```bash
   aws ssm put-parameter --overwrite --type SecureString \
     --name /asistente-ia/prod/ANTHROPIC_API_KEY --value 'sk-ant-...'
   ```
   Carga `POSTGRES_PASSWORD`, `ANTHROPIC_API_KEY`, `UI_USUARIO`, `UI_CLAVE_HASH`, `WEBHOOK_SECRETO_ENTRANTE` y, si se usan, `WEBHOOK_SALIDA_URL` y `WEBHOOK_SECRETO_SALIDA`.
   El user_data ya corrió en el primer arranque, así que regenera `.env.prod` sin recrear la instancia: entra con `aws ssm start-session --target <instancia_id>` y vuelve a correr el paso 4 del user_data, o reinicia la instancia con los valores ya cargados antes del primer `up`.
5. **Key de la interfaz.** Dentro de la sesión SSM:
   ```bash
   cd /opt/asistente
   sudo docker compose -f docker-compose.prod.yml --env-file .env.prod exec api \
     python -m scripts.api_keys crear --nombre interfaz-web --permisos lectura,agente,admin
   ```
   Guarda la key en `/asistente-ia/prod/WEB_API_KEY`, ponla en `.env.prod` y haz `up -d web`.
6. **Deploys siguientes (opcional).** En GitHub → Settings → Variables crea `AWS_ROLE_ARN` (salida `rol_github_arn`), `AWS_REGION` y `AWS_INSTANCE_ID` (salida `instancia_id`). Después lanza *Deploy a AWS (NO PROBADO)* con el SHA a desplegar.

Si la cuenta ya tiene el proveedor OIDC de GitHub, usa `crear_proveedor_oidc = false`.

## Cómo destruirlo

```bash
cd infra/terraform
terraform destroy
```

`terraform destroy` borra todo, **incluido el disco con Postgres**. Antes, saca un respaldo (`scripts.respaldo` dentro de la instancia) y cópialo fuera. Los parámetros de Parameter Store también se borran.

## Qué no cubre

- **Respaldos automáticos fuera de la instancia.** Lo siguiente sería un cron con `scripts.respaldo` y `aws s3 cp`, o snapshots de EBS con Data Lifecycle Manager.
- **Alta disponibilidad.** Es una sola instancia y no hay balanceador.
- **Postgres administrado (RDS).** Cuesta más (~$15+/mes la más chica) y para este volumen no hace falta.
