# Secretos en Parameter Store (SecureString, cifrados con la llave aws/ssm; los parámetros
# estándar no cuestan). Terraform los crea con un valor de relleno y NO vuelve a tocar el valor
# (ignore_changes): los reales se cargan con `aws ssm put-parameter --overwrite` y así nunca
# pasan por el estado de Terraform. Ver README.md.

locals {
  prefijo_parametros = "/${var.nombre}/prod"
  secretos = toset([
    "POSTGRES_PASSWORD",
    "ANTHROPIC_API_KEY",
    "UI_USUARIO",
    "UI_CLAVE_HASH",
    "WEB_API_KEY",
    "WEBHOOK_SECRETO_ENTRANTE",
    "WEBHOOK_SECRETO_SALIDA",
    "WEBHOOK_SALIDA_URL",
  ])
}

resource "aws_ssm_parameter" "secreto" {
  for_each = local.secretos
  name     = "${local.prefijo_parametros}/${each.key}"
  type     = "SecureString"
  value    = "CAMBIAR"

  lifecycle {
    ignore_changes = [value]
  }
}
