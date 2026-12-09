# ==========================================================
# CircleCI OIDC role ki permissions + EKS access entry
#
# Ye wo hissa hai jo EKS cluster recreate hone par har baar
# manually banana parta tha. Ab Terraform sambhalta hai.
# ==========================================================

data "aws_caller_identity" "current" {}

locals {
  account_id = data.aws_caller_identity.current.account_id
}

# ---------- EKS access entry ----------
# NOTE: EKS cluster ye module nahi banata - maujooda cluster
# maan kar chalta hai. Cluster na ho to manage_eks_access=false.
data "aws_eks_cluster" "main" {
  count = var.manage_eks_access ? 1 : 0
  name  = var.eks_cluster_name
}

resource "aws_eks_access_entry" "circleci" {
  count         = var.manage_eks_access ? 1 : 0
  cluster_name  = data.aws_eks_cluster.main[0].name
  principal_arn = "arn:aws:iam::${local.account_id}:role/${var.circleci_role_name}"
  type          = "STANDARD"
}

resource "aws_eks_access_policy_association" "circleci" {
  count         = var.manage_eks_access ? 1 : 0
  cluster_name  = data.aws_eks_cluster.main[0].name
  principal_arn = aws_eks_access_entry.circleci[0].principal_arn
  policy_arn    = "arn:aws:eks::aws:cluster-access-policy/AmazonEKSClusterAdminPolicy"

  access_scope {
    type = "cluster"
  }
}

# ---------- CircleCI role permissions ----------
data "aws_iam_policy_document" "circleci_invoke" {
  statement {
    sid    = "InvokeAgentCoreRuntimes"
    effect = "Allow"
    actions = ["bedrock-agentcore:InvokeAgentRuntime"]
    resources = [
      "arn:aws:bedrock-agentcore:${var.region}:${local.account_id}:runtime/${var.cloudwatch_runtime_name}-*",
      "arn:aws:bedrock-agentcore:${var.region}:${local.account_id}:runtime/${var.cloudwatch_runtime_name}-*/runtime-endpoint/*",
      "arn:aws:bedrock-agentcore:${var.region}:${local.account_id}:runtime/${var.rca_runtime_name}-*",
      "arn:aws:bedrock-agentcore:${var.region}:${local.account_id}:runtime/${var.rca_runtime_name}-*/runtime-endpoint/*",
    ]
  }

  statement {
    sid       = "InvokeRegressionLambda"
    effect    = "Allow"
    actions   = ["lambda:InvokeFunction"]
    resources = ["arn:aws:lambda:${var.region}:${local.account_id}:function:regression-worker"]
  }

  statement {
    sid    = "EksDescribe"
    effect = "Allow"
    actions = [
      "eks:DescribeCluster",
      "eks:ListClusters",
    ]
    resources = ["*"]
  }
}

resource "aws_iam_role_policy" "circleci_invoke" {
  name   = "circleci-pipeline-invoke"
  role   = var.circleci_role_name
  policy = data.aws_iam_policy_document.circleci_invoke.json
}
