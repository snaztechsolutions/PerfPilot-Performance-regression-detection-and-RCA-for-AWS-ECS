variable "region" {
  description = "AWS region"
  type        = string
  default     = "us-east-1"
}

variable "vpc_id" {
  description = "VPC jahan sab kuch banega"
  type        = string
  default     = "vpc-xxxxxxxxxxxxxxxxx"
}

variable "subnet_ids" {
  description = "ALB aur ECS tasks ke liye subnets (kam az kam 2 alag AZ)"
  type        = list(string)
  default = [
    "subnet-aaaaaaaaaaaaaaaaa",
    "subnet-bbbbbbbbbbbbbbbbb",
  ]
}

# ---------- ECS ----------
variable "ecs_cluster_name" {
  type    = string
  default = "test-ecs-cluster"
}

variable "ecs_service_name" {
  type    = string
  default = "service-a"
}

variable "container_name" {
  type    = string
  default = "service-a"
}

variable "container_port" {
  type    = number
  default = 3000
}

variable "container_image" {
  description = "ECR image URI"
  type        = string
  default     = "123456789012.dkr.ecr.us-east-1.amazonaws.com/service-a:latest"
}

variable "task_cpu" {
  type    = string
  default = "256"
}

variable "task_memory" {
  type    = string
  default = "512"
}

variable "desired_count" {
  description = "Kitne tasks chalein. Kharcha bachana ho to 0 kar dein - ALB bacha rahega."
  type        = number
  default     = 1
}

# ---------- ALB ----------
variable "alb_name" {
  type    = string
  default = "ecs-test-alb"
}

variable "target_group_name" {
  type    = string
  default = "ecs-test-tg"
}

variable "health_check_path" {
  type    = string
  default = "/health"
}

variable "enable_deletion_protection" {
  description = "true rakhein - warna ALB galti se delete ho jata hai aur saare ARNs badal jate hain"
  type        = bool
  default     = true
}

# ---------- EKS ----------
variable "eks_cluster_name" {
  description = "Maujooda EKS cluster ka naam (ye module cluster nahi banata, sirf access entry)"
  type        = string
  default     = "my_cluster"
}

variable "manage_eks_access" {
  description = "false kar dein agar EKS cluster maujood nahi"
  type        = bool
  default     = true
}

# ---------- CircleCI ----------
variable "circleci_role_name" {
  type    = string
  default = "circleci-eks-oidc-role"
}

variable "cloudwatch_runtime_name" {
  description = "AgentCore runtime naam - IAM policy scope ke liye"
  type        = string
  default     = "ecs_cloudwatch_rca_runtime"
}

variable "rca_runtime_name" {
  type    = string
  default = "rca_worker_runtime"
}
