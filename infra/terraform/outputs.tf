output "ip_publica" {
  description = "IP elástica: crea un registro A de var.dominio que apunte aquí."
  value       = aws_eip.app.public_ip
}

output "url" {
  value = "https://${var.dominio}"
}

output "instancia_id" {
  description = "Para SSM (aws ssm start-session --target ...) y la variable AWS_INSTANCE_ID de GitHub."
  value       = aws_instance.app.id
}

output "rol_github_arn" {
  description = "Variable AWS_ROLE_ARN del repositorio para deploy.yml."
  value       = aws_iam_role.github_deploy.arn
}

output "prefijo_parametros" {
  description = "Dónde cargar los secretos con aws ssm put-parameter."
  value       = local.prefijo_parametros
}
