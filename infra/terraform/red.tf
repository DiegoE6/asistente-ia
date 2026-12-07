# Red mínima: una VPC con una subred pública. Sin NAT Gateway (~$32/mes): la instancia sale a
# internet por su IP elástica (Anthropic, GHCR, descarga de modelos).

resource "aws_vpc" "main" {
  cidr_block           = "10.20.0.0/16"
  enable_dns_support   = true
  enable_dns_hostnames = true
  tags                 = { Name = var.nombre }
}

resource "aws_internet_gateway" "main" {
  vpc_id = aws_vpc.main.id
  tags   = { Name = var.nombre }
}

data "aws_availability_zones" "available" {
  state = "available"
}

resource "aws_subnet" "public" {
  vpc_id                  = aws_vpc.main.id
  cidr_block              = "10.20.1.0/24"
  availability_zone       = data.aws_availability_zones.available.names[0]
  map_public_ip_on_launch = false # la IP pública es la elástica
  tags                    = { Name = "${var.nombre}-publica" }
}

resource "aws_route_table" "public" {
  vpc_id = aws_vpc.main.id

  route {
    cidr_block = "0.0.0.0/0"
    gateway_id = aws_internet_gateway.main.id
  }

  tags = { Name = "${var.nombre}-publica" }
}

resource "aws_route_table_association" "public" {
  subnet_id      = aws_subnet.public.id
  route_table_id = aws_route_table.public.id
}

# Solo 80 (redirige a HTTPS y valida Let's Encrypt) y 443 hacia Caddy, desde cidrs_permitidos.
# Sin SSH: la instancia se administra con SSM Session Manager.
resource "aws_security_group" "proxy" {
  name        = "${var.nombre}-proxy"
  description = "Solo HTTP/HTTPS hacia Caddy"
  vpc_id      = aws_vpc.main.id
  tags        = { Name = "${var.nombre}-proxy" }
}

resource "aws_vpc_security_group_ingress_rule" "http" {
  for_each          = toset(var.cidrs_permitidos)
  security_group_id = aws_security_group.proxy.id
  description       = "HTTP (redirige a HTTPS)"
  cidr_ipv4         = each.value
  ip_protocol       = "tcp"
  from_port         = 80
  to_port           = 80
}

resource "aws_vpc_security_group_ingress_rule" "https" {
  for_each          = toset(var.cidrs_permitidos)
  security_group_id = aws_security_group.proxy.id
  description       = "HTTPS"
  cidr_ipv4         = each.value
  ip_protocol       = "tcp"
  from_port         = 443
  to_port           = 443
}

resource "aws_vpc_security_group_ingress_rule" "http3" {
  for_each          = toset(var.cidrs_permitidos)
  security_group_id = aws_security_group.proxy.id
  description       = "HTTP/3 (QUIC)"
  cidr_ipv4         = each.value
  ip_protocol       = "udp"
  from_port         = 443
  to_port           = 443
}

# Salida solo por HTTPS (443/tcp): API de Anthropic, GHCR, descarga de modelos, repositorios de
# dnf y APIs de AWS (SSM). El DNS y el NTP de AWS (169.254.x.x) no pasan por el security group.
# El destino es 0.0.0.0/0 porque esos servicios viven detrás de CDNs con IPs que cambian
# (Trivy AWS-0104: hallazgo aceptado y documentado en docs/fase-11-produccion.md).
resource "aws_vpc_security_group_egress_rule" "https" {
  security_group_id = aws_security_group.proxy.id
  description       = "Salida HTTPS"
  cidr_ipv4         = "0.0.0.0/0"
  ip_protocol       = "tcp"
  from_port         = 443
  to_port           = 443
}
