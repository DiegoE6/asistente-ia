variable "region" {
  description = "Región de AWS (us-east-1 es de las más baratas)."
  type        = string
  default     = "us-east-1"
}

variable "nombre" {
  description = "Prefijo de los recursos y de los parámetros en Parameter Store."
  type        = string
  default     = "asistente-ia"
}

variable "tipo_instancia" {
  description = "Tipo de EC2. t3.medium (2 vCPU, 4 GB): la RAM medida del stack cabe con swap de 2 GB."
  type        = string
  default     = "t3.medium"
}

variable "disco_gb" {
  description = "Disco raíz gp3 (imágenes ~1.3 GB, modelos ~1.4 GB, Postgres y respaldos)."
  type        = number
  default     = 30
}

# SIN valor por defecto a propósito: nunca queda abierto a todo internet por accidente.
# Tu IP pública: curl -s https://checkip.amazonaws.com  ->  ["203.0.113.7/32"]
variable "cidrs_permitidos" {
  description = "Redes que pueden entrar a 80/443 (CIDR). Obligatorio; p. ej. [\"203.0.113.7/32\"]."
  type        = list(string)

  validation {
    condition     = length(var.cidrs_permitidos) > 0 && alltrue([for c in var.cidrs_permitidos : can(cidrhost(c, 0))])
    error_message = "cidrs_permitidos necesita al menos un CIDR válido, por ejemplo [\"203.0.113.7/32\"]."
  }
}

variable "dominio" {
  description = "Dominio que apunta a la IP elástica (registro A). Caddy saca el certificado con Let's Encrypt."
  type        = string
}

variable "correo_tls" {
  description = "Correo para Let's Encrypt (avisos de vencimiento)."
  type        = string
}

variable "image_tag" {
  description = "SHA completo del commit cuyas imágenes se despliegan (nunca latest: el deploy debe ser reproducible)."
  type        = string

  validation {
    condition     = can(regex("^[0-9a-f]{40}$", var.image_tag))
    error_message = "image_tag debe ser el SHA completo (40 caracteres hex) de un commit publicado en GHCR."
  }
}

variable "registro" {
  description = "Prefijo de las imágenes en GHCR (en minúsculas)."
  type        = string
  default     = "ghcr.io/diegoe6"
}

variable "github_repo" {
  description = "Repositorio (dueño/nombre) cuyo workflow deploy.yml puede asumir el rol."
  type        = string
  default     = "DiegoE6/asistente-ia"
}

variable "github_rama" {
  description = "Rama desde la que se permite desplegar."
  type        = string
  default     = "main"
}

variable "crear_proveedor_oidc" {
  description = "false si la cuenta ya tiene el proveedor OIDC de GitHub (solo puede haber uno)."
  type        = bool
  default     = true
}
