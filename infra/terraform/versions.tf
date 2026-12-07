# Infraestructura en AWS para correr docker-compose.prod.yml en una sola instancia (fase 11).
# VALIDADA, NO APLICADA: el proyecto no está desplegado. Ver infra/terraform/README.md.

terraform {
  required_version = ">= 1.10"

  required_providers {
    aws = {
      source  = "hashicorp/aws"
      version = "~> 6.0"
    }
  }

  # Estado local (un solo operador). Para un equipo, un bucket S3 con bloqueo:
  # backend "s3" {
  #   bucket       = "mi-estado-terraform"
  #   key          = "asistente-ia/prod.tfstate"
  #   region       = "us-east-1"
  #   use_lockfile = true
  #   encrypt      = true
  # }
}

provider "aws" {
  region = var.region

  default_tags {
    tags = {
      Proyecto  = var.nombre
      Entorno   = "prod"
      Terraform = "true"
    }
  }
}
