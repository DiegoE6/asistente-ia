# Amazon Linux 2023 (x86_64), la AMI más reciente según el parámetro público de AWS.
data "aws_ssm_parameter" "al2023" {
  name = "/aws/service/ami-amazon-linux-latest/al2023-ami-kernel-default-x86_64"
}

locals {
  user_data = templatefile("${path.module}/user_data.sh.tftpl", {
    region             = var.region
    prefijo_parametros = local.prefijo_parametros
    dominio            = var.dominio
    correo_tls         = var.correo_tls
    imagen_api         = "${var.registro}/asistente-ia-api:${var.image_tag}"
    imagen_web         = "${var.registro}/asistente-ia-web:${var.image_tag}"
    compose            = file("${path.module}/../../docker-compose.prod.yml")
    caddyfile          = file("${path.module}/../../deploy/Caddyfile")
  })
}

resource "aws_instance" "app" {
  ami                    = data.aws_ssm_parameter.al2023.value
  instance_type          = var.tipo_instancia
  subnet_id              = aws_subnet.public.id
  vpc_security_group_ids = [aws_security_group.proxy.id]
  iam_instance_profile   = aws_iam_instance_profile.instancia.name

  # Comprimido: el compose y el Caddyfile van dentro y el límite de user_data es 16 KB.
  user_data_base64            = base64gzip(local.user_data)
  user_data_replace_on_change = false # los deploys siguientes van por deploy.yml, no recreando

  # IMDSv2 obligatorio: el token de metadatos no se puede robar con un simple GET (SSRF).
  metadata_options {
    http_tokens                 = "required"
    http_put_response_hop_limit = 1 # los contenedores no alcanzan las credenciales del rol
    http_endpoint               = "enabled"
  }

  root_block_device {
    volume_type           = "gp3"
    volume_size           = var.disco_gb
    encrypted             = true
    delete_on_termination = true
  }

  tags = { Name = var.nombre }

  lifecycle {
    ignore_changes = [ami] # una AMI nueva no debe recrear el servidor con sus datos
  }
}

resource "aws_eip" "app" {
  domain   = "vpc"
  instance = aws_instance.app.id
  tags     = { Name = var.nombre }
}
