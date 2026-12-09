#!/usr/bin/env bash
# ==========================================================
# import.sh - bring existing resources into the Terraform state
#
# IMPORTANT: run this BEFORE the first `terraform apply`.
# Otherwise Terraform reports "already exists" errors,
# or worse, it will delete the existing resources and create new ones
# (and every ARN would change).
#
# Importing a resource that does not exist will fail, which is fine:
# `apply` will create it.
# ==========================================================
set +e

REGION="us-east-1"
ACCOUNT="123456789012"

echo ">>> ECS cluster"
terraform import aws_ecs_cluster.main test-ecs-cluster

echo ">>> ECS service"
terraform import aws_ecs_service.main test-ecs-cluster/service-a

echo ">>> Target group"
TG=$(aws elbv2 describe-target-groups --names ecs-test-tg --region $REGION \
     --query "TargetGroups[0].TargetGroupArn" --output text 2>/dev/null)
[ -n "$TG" ] && [ "$TG" != "None" ] && terraform import aws_lb_target_group.main "$TG"

echo ">>> Load balancer"
LB=$(aws elbv2 describe-load-balancers --names ecs-test-alb --region $REGION \
     --query "LoadBalancers[0].LoadBalancerArn" --output text 2>/dev/null)
if [ -n "$LB" ] && [ "$LB" != "None" ]; then
  terraform import aws_lb.main "$LB"

  echo ">>> Listener"
  LSN=$(aws elbv2 describe-listeners --load-balancer-arn "$LB" --region $REGION \
        --query "Listeners[0].ListenerArn" --output text 2>/dev/null)
  [ -n "$LSN" ] && [ "$LSN" != "None" ] && terraform import aws_lb_listener.http "$LSN"
fi

echo ">>> ECR repos"
terraform import aws_ecr_repository.cloudwatch_agent ecs-cloudwatch-rca
terraform import aws_ecr_repository.rca_agent rca-worker

echo ">>> AgentCore IAM roles"
terraform import aws_iam_role.agentcore_cloudwatch AgentCoreCloudWatchRcaRole
terraform import aws_iam_role.agentcore_rca AgentCoreRcaWorkerRole

echo ">>> EKS access entry"
terraform import 'aws_eks_access_entry.circleci[0]' \
  "my_cluster:arn:aws:iam::${ACCOUNT}:role/circleci-eks-oidc-role"

echo ""
echo "=============================================="
echo "Import finished. Now be sure to run:"
echo "  terraform plan"
echo ""
echo "If the plan shows any 'destroy' or 'replace',"
echo "do NOT apply - review it first."
echo "=============================================="
