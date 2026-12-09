# ==========================================================
# AgentCore runtimes ke execution roles
#
# NOTE: runtimes khud Terraform se manage NAHI ho rahe.
# Wajah: har runtime ko ECR container image chahiye, jo
# deploy.ps1 build kar ke push karta hai. Terraform image
# build nahi karta - to runtime create/update wahin rehne
# diya hai. Yahan sirf IAM roles hain, jo stable rehte hain.
# ==========================================================

data "aws_iam_policy_document" "agentcore_assume" {
  statement {
    actions = ["sts:AssumeRole"]

    principals {
      type        = "Service"
      identifiers = ["bedrock-agentcore.amazonaws.com"]
    }

    condition {
      test     = "StringEquals"
      variable = "aws:SourceAccount"
      values   = [local.account_id]
    }

    condition {
      test     = "ArnLike"
      variable = "aws:SourceArn"
      values   = ["arn:aws:bedrock-agentcore:${var.region}:${local.account_id}:*"]
    }
  }
}

# ---------- Shared: ECR pull + logs ----------
data "aws_iam_policy_document" "agentcore_base" {
  statement {
    effect = "Allow"
    actions = [
      "ecr:GetAuthorizationToken",
      "ecr:BatchCheckLayerAvailability",
      "ecr:BatchGetImage",
      "ecr:GetDownloadUrlForLayer",
    ]
    resources = ["*"]
  }

  statement {
    effect = "Allow"
    actions = [
      "logs:CreateLogGroup",
      "logs:CreateLogStream",
      "logs:PutLogEvents",
      "logs:DescribeLogStreams",
      "xray:PutTraceSegments",
      "xray:PutTelemetryRecords",
      "cloudwatch:PutMetricData",
    ]
    resources = ["*"]
  }
}

# ---------- CloudWatch agent role ----------
resource "aws_iam_role" "agentcore_cloudwatch" {
  name               = "AgentCoreCloudWatchRcaRole"
  assume_role_policy = data.aws_iam_policy_document.agentcore_assume.json
}

data "aws_iam_policy_document" "agentcore_cloudwatch" {
  source_policy_documents = [data.aws_iam_policy_document.agentcore_base.json]

  statement {
    effect = "Allow"
    actions = [
      "cloudwatch:GetMetricStatistics",
      "cloudwatch:GetMetricData",
      "cloudwatch:ListMetrics",
    ]
    resources = ["*"]
  }
}

resource "aws_iam_role_policy" "agentcore_cloudwatch" {
  name   = "agentcore-cw-rca"
  role   = aws_iam_role.agentcore_cloudwatch.id
  policy = data.aws_iam_policy_document.agentcore_cloudwatch.json
}

# ---------- RCA agent role ----------
resource "aws_iam_role" "agentcore_rca" {
  name               = "AgentCoreRcaWorkerRole"
  assume_role_policy = data.aws_iam_policy_document.agentcore_assume.json
}

data "aws_iam_policy_document" "agentcore_rca" {
  source_policy_documents = [data.aws_iam_policy_document.agentcore_base.json]

  statement {
    effect = "Allow"
    actions = [
      "bedrock:InvokeModel",
      "bedrock:InvokeModelWithResponseStream",
    ]
    resources = ["*"]
  }
}

resource "aws_iam_role_policy" "agentcore_rca" {
  name   = "agentcore-rca-worker"
  role   = aws_iam_role.agentcore_rca.id
  policy = data.aws_iam_policy_document.agentcore_rca.json
}

# ---------- ECR repos ----------
resource "aws_ecr_repository" "cloudwatch_agent" {
  name                 = "ecs-cloudwatch-rca"
  image_tag_mutability = "MUTABLE"

  image_scanning_configuration {
    scan_on_push = true
  }
}

resource "aws_ecr_repository" "rca_agent" {
  name                 = "rca-worker"
  image_tag_mutability = "MUTABLE"

  image_scanning_configuration {
    scan_on_push = true
  }
}
