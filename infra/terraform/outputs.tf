# ==========================================================
# Ye values CircleCI context me daalni hoti hain.
# `terraform output` se kabhi bhi dobara mil jayengi.
# ==========================================================

output "ecs_cluster_name" {
  value = aws_ecs_cluster.main.name
}

output "ecs_service_name" {
  value = aws_ecs_service.main.name
}

output "target_group_arn" {
  value = aws_lb_target_group.main.arn
}

output "load_balancer_arn" {
  value = aws_lb.main.arn
}

output "alb_dns_name" {
  description = "k6 script me ye URL daalein"
  value       = "http://${aws_lb.main.dns_name}"
}

output "alb_health_url" {
  value = "http://${aws_lb.main.dns_name}${var.health_check_path}"
}

output "eks_cluster_name" {
  value = var.eks_cluster_name
}

output "ecr_cloudwatch_agent" {
  value = aws_ecr_repository.cloudwatch_agent.repository_url
}

output "ecr_rca_agent" {
  value = aws_ecr_repository.rca_agent.repository_url
}

output "agentcore_cloudwatch_role_arn" {
  description = "deploy.ps1 me ROLE_NAME ke taur par"
  value       = aws_iam_role.agentcore_cloudwatch.arn
}

output "agentcore_rca_role_arn" {
  value = aws_iam_role.agentcore_rca.arn
}

# ---------- Copy-paste ke liye ----------
output "circleci_context_values" {
  description = "Seedha CircleCI context me daal dein"
  value       = <<-EOT

    ECS_CLUSTER_NAME  = ${aws_ecs_cluster.main.name}
    ECS_SERVICE_NAME  = ${aws_ecs_service.main.name}
    TARGET_GROUP_ARN  = ${aws_lb_target_group.main.arn}
    LOAD_BALANCER_ARN = ${aws_lb.main.arn}
    EKS_CLUSTER_NAME  = ${var.eks_cluster_name}
    AWS_REGION        = ${var.region}

    k6 URL            = http://${aws_lb.main.dns_name}${var.health_check_path}

    Ab bhi manually daalne hain (deploy.ps1 se milte hain):
    AGENTCORE_RUNTIME_ARN     = <cloudwatch deploy.ps1>
    RCA_AGENTCORE_RUNTIME_ARN = <rca deploy.ps1>
  EOT
}
