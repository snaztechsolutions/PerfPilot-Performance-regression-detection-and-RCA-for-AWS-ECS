#!/usr/bin/env bash
# ==========================================================
# Build the ARM64 image and push it to ECR.
#
# Usage:
#   ./build-push.sh <account-id> [region] [repo-name]
#
# Creates the ECR repository if it does not exist. Creates nothing else.
# ==========================================================
set -euo pipefail

ACCOUNT="${1:?Usage: ./build-push.sh <account-id> [region] [repo-name]}"
REGION="${2:-us-east-1}"
REPO="${3:-ecs-cloudwatch-rca}"
TAG="$(date +%Y%m%d-%H%M%S)"

REGISTRY="${ACCOUNT}.dkr.ecr.${REGION}.amazonaws.com"
ECR_URI="${REGISTRY}/${REPO}"

echo "Account : ${ACCOUNT}"
echo "Region  : ${REGION}"
echo "Image   : ${ECR_URI}:${TAG}"
echo ""

# Fail early if the credentials point at a different account than requested.
CURRENT="$(aws sts get-caller-identity --query Account --output text)"
if [ "$CURRENT" != "$ACCOUNT" ]; then
  echo "ERROR: credentials are for account ${CURRENT}, not ${ACCOUNT}"
  exit 1
fi

echo ">>> [1/4] ECR repository"
if aws ecr describe-repositories --repository-names "$REPO" --region "$REGION" >/dev/null 2>&1; then
  echo "    exists: $REPO"
else
  aws ecr create-repository --repository-name "$REPO" --region "$REGION" >/dev/null
  echo "    created: $REPO"
fi

echo ""
echo ">>> [2/4] ECR login"
aws ecr get-login-password --region "$REGION" \
  | docker login --username AWS --password-stdin "$REGISTRY"

echo ""
echo ">>> [3/4] ARM64 builder"
# AgentCore only accepts linux/arm64. On an x86 machine this needs emulation.
docker run --rm --privileged tonistiigi/binfmt --install arm64 >/dev/null 2>&1 || true
docker buildx inspect agentcore-builder >/dev/null 2>&1 \
  || docker buildx create --name agentcore-builder --use
docker buildx use agentcore-builder

echo ""
echo ">>> [4/4] Build and push (10-20 minutes on x86)"
docker buildx build \
  --platform linux/arm64 \
  -t "${ECR_URI}:${TAG}" \
  -t "${ECR_URI}:latest" \
  --push \
  .

echo ""
echo "=============================================="
echo "IMAGE_URI=${ECR_URI}:${TAG}"
echo "=============================================="
echo ""
echo "Verify the architecture:"
echo "  docker manifest inspect ${ECR_URI}:latest | grep architecture"
