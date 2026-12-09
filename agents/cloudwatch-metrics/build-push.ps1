# ==========================================================
# Build the ARM64 image and push it to ECR.
#
# Usage:
#   .\build-push.ps1 -Account 123456789012
#   .\build-push.ps1 -Account 123456789012 -Region us-west-2 -Repo my-agent
#
# Creates the ECR repository if it does not exist. Creates nothing else.
# ==========================================================

param(
    [Parameter(Mandatory=$true)][string]$Account,
    [string]$Region = "us-east-1",
    [string]$Repo   = "ecs-cloudwatch-rca"
)

$ErrorActionPreference = "Continue"
$ProgressPreference    = "SilentlyContinue"

$Tag      = Get-Date -Format "yyyyMMdd-HHmmss"
$Registry = "$Account.dkr.ecr.$Region.amazonaws.com"
$EcrUri   = "$Registry/$Repo"

Write-Host "Account : $Account"
Write-Host "Region  : $Region"
Write-Host "Image   : ${EcrUri}:$Tag"

# Fail early if the credentials point at a different account than requested.
$current = aws sts get-caller-identity --query Account --output text
if ($current -ne $Account) {
    Write-Host "ERROR: credentials are for account $current, not $Account" -ForegroundColor Red
    exit 1
}

Write-Host "`n>>> [1/4] ECR repository"
aws ecr describe-repositories --repository-names $Repo --region $Region 2>$null | Out-Null
if ($LASTEXITCODE -ne 0) {
    aws ecr create-repository --repository-name $Repo --region $Region | Out-Null
    Write-Host "    created: $Repo"
} else {
    Write-Host "    exists: $Repo"
}

Write-Host "`n>>> [2/4] ECR login"
# The --password-stdin pipe corrupts the token in PowerShell and ECR returns
# 400 Bad Request. Passing it as a variable avoids that.
$pw = aws ecr get-login-password --region $Region
if ([string]::IsNullOrWhiteSpace($pw)) {
    Write-Host "ERROR: could not obtain an ECR password" -ForegroundColor Red
    exit 1
}
docker login --username AWS --password $pw $Registry 2>&1 | Out-Null
$pw = $null
if ($LASTEXITCODE -ne 0) {
    Write-Host "ERROR: ECR login failed" -ForegroundColor Red
    exit 1
}
Write-Host "    login succeeded"

Write-Host "`n>>> [3/4] ARM64 builder"
# AgentCore only accepts linux/arm64. On an x86 machine this needs emulation.
docker run --rm --privileged tonistiigi/binfmt --install arm64 2>$null | Out-Null
$builders = (docker buildx ls 2>$null | Out-String)
if ($builders -match "agentcore-builder") {
    docker buildx use agentcore-builder 2>$null
} else {
    docker buildx create --name agentcore-builder --use 2>$null | Out-Null
}

Write-Host "`n>>> [4/4] Build and push (10-20 minutes on x86)"
docker buildx build --platform linux/arm64 `
    -t "${EcrUri}:$Tag" -t "${EcrUri}:latest" `
    --push .

if ($LASTEXITCODE -ne 0) {
    Write-Host "`nBuild or push failed" -ForegroundColor Red
    exit 1
}

Write-Host "`n=============================================="  -ForegroundColor Green
Write-Host "IMAGE_URI=${EcrUri}:$Tag" -ForegroundColor Green
Write-Host "=============================================="  -ForegroundColor Green
Write-Host ""
Write-Host "Verify the architecture:"
Write-Host "  docker manifest inspect ${EcrUri}:latest | Select-String architecture"
