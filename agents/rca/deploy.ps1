# ==========================================================
# RCA Agent - AgentCore Runtime deploy (Windows / PowerShell)
#
# Usage:
#   cd <this folder>
#   .\deploy.ps1
#
# Agar "running scripts is disabled" error aaye:
#   Set-ExecutionPolicy -Scope Process -ExecutionPolicy Bypass
#
# Requires Docker Desktop to be running and `aws configure` already done.
# ==========================================================

# NOTE: "Stop" cannot be used here. Native commands such as docker and aws
# write ordinary messages to stderr, and PowerShell treats those as
# terminating errors and stops the script. So $LASTEXITCODE is checked
# explicitly after every command instead.
$ErrorActionPreference = "Continue"
$ProgressPreference = "SilentlyContinue"

$AWS_REGION   = if ($env:AWS_REGION)   { $env:AWS_REGION }   else { "us-east-1" }
$ACCOUNT_ID   = if ($env:ACCOUNT_ID)   { $env:ACCOUNT_ID }   else { "123456789012" }
$ECR_REPO     = if ($env:ECR_REPO)     { $env:ECR_REPO }     else { "rca-worker" }
$RUNTIME_NAME = if ($env:RUNTIME_NAME) { $env:RUNTIME_NAME } else { "rca_worker_runtime" }
$ROLE_NAME    = if ($env:ROLE_NAME)    { $env:ROLE_NAME }    else { "AgentCoreRcaWorkerRole" }
$IMAGE_TAG    = Get-Date -Format "yyyyMMdd-HHmmss"

$REGISTRY = "$ACCOUNT_ID.dkr.ecr.$AWS_REGION.amazonaws.com"
$ECR_URI  = "$REGISTRY/$ECR_REPO"
$ROLE_ARN = "arn:aws:iam::${ACCOUNT_ID}:role/$ROLE_NAME"

Write-Host "=== Region  : $AWS_REGION"
Write-Host "=== Image   : ${ECR_URI}:$IMAGE_TAG"
Write-Host "=== Runtime : $RUNTIME_NAME"

# ----------------------------------------------------------
# 0. Pre-flight checks
# ----------------------------------------------------------
Write-Host "`n>>> [0/5] Checking tools..."
foreach ($tool in @("docker", "aws")) {
    if (-not (Get-Command $tool -ErrorAction SilentlyContinue)) {
        Write-Host "ERROR: '$tool' not found. Install it and add it to PATH." -ForegroundColor Red
        exit 1
    }
}
docker info 2>$null | Out-Null
if ($LASTEXITCODE -ne 0) {
    Write-Host "ERROR: Docker Desktop is not running. Start it first." -ForegroundColor Red
    exit 1
}
Write-Host "    docker + aws OK"

# ----------------------------------------------------------
# 1. ECR repo + login
# ----------------------------------------------------------
Write-Host "`n>>> [1/5] ECR repository..."
aws ecr describe-repositories --repository-names $ECR_REPO --region $AWS_REGION 2>$null | Out-Null
if ($LASTEXITCODE -ne 0) {
    aws ecr create-repository --repository-name $ECR_REPO --region $AWS_REGION | Out-Null
    Write-Host "    Repo created"
} else {
    Write-Host "    Repo already exists"
}

# NOTE: the --password-stdin pipe mangles the encoding in PowerShell,
# corrupts the token and ECR replies 400 Bad Request, so a variable is
# used instead. It prints a warning (the password may be visible in the
# process list) but the token expires after 12 hours.
$ecrPassword = aws ecr get-login-password --region $AWS_REGION
if ([string]::IsNullOrWhiteSpace($ecrPassword)) {
    Write-Host "ERROR: could not get an ECR password - check your AWS credentials" -ForegroundColor Red
    exit 1
}

docker login --username AWS --password $ecrPassword $REGISTRY 2>&1 | Out-Null
if ($LASTEXITCODE -ne 0) {
    Write-Host "ECR login failed" -ForegroundColor Red
    Write-Host "Try:" -ForegroundColor Yellow
    Write-Host "  1. Docker Desktop restart" -ForegroundColor Yellow
    Write-Host "  2. Remove the 'credsStore' line from %USERPROFILE%\.docker\config.json" -ForegroundColor Yellow
    exit 1
}
$ecrPassword = $null
Write-Host "    Login Succeeded"

# ----------------------------------------------------------
# 2. ARM64 build + push
# ----------------------------------------------------------
Write-Host "`n>>> [2/5] Building ARM64 image (this takes a while)..."
$builders = (docker buildx ls 2>$null | Out-String)
if ($builders -match "agentcore-builder") {
    Write-Host "    Using existing builder"
    docker buildx use agentcore-builder 2>$null
} else {
    Write-Host "    Creating buildx builder..."
    docker buildx create --name agentcore-builder --use 2>$null | Out-Null
    if ($LASTEXITCODE -ne 0) {
        Write-Host "ERROR: could not create the buildx builder." -ForegroundColor Red
        Write-Host "In Docker Desktop, enable Settings > General > 'Use containerd', or enable buildx." -ForegroundColor Yellow
        exit 1
    }
}

# QEMU is required for ARM64 emulation on an x86 machine
docker run --rm --privileged tonistiigi/binfmt --install arm64 2>$null | Out-Null

docker buildx build --platform linux/arm64 `
    -t "${ECR_URI}:$IMAGE_TAG" `
    -t "${ECR_URI}:latest" `
    --push .
if ($LASTEXITCODE -ne 0) { Write-Host "Docker build/push failed" -ForegroundColor Red; exit 1 }

# ----------------------------------------------------------
# 3. IAM execution role
# ----------------------------------------------------------
Write-Host "`n>>> [3/5] IAM role..."
$trustPath = Join-Path $env:TEMP "agentcore-rca-trust.json"
$permPath  = Join-Path $env:TEMP "agentcore-rca-perms.json"

$trust = @"
{
  "Version": "2012-10-17",
  "Statement": [{
    "Effect": "Allow",
    "Principal": {"Service": "bedrock-agentcore.amazonaws.com"},
    "Action": "sts:AssumeRole",
    "Condition": {
      "StringEquals": {"aws:SourceAccount": "$ACCOUNT_ID"},
      "ArnLike": {"aws:SourceArn": "arn:aws:bedrock-agentcore:${AWS_REGION}:${ACCOUNT_ID}:*"}
    }
  }]
}
"@
Set-Content -Path $trustPath -Value $trust -Encoding ascii

aws iam get-role --role-name $ROLE_NAME 2>$null | Out-Null
if ($LASTEXITCODE -ne 0) {
    aws iam create-role --role-name $ROLE_NAME `
        --assume-role-policy-document "file://$trustPath" | Out-Null
    Write-Host "    Role created: $ROLE_NAME"
} else {
    Write-Host "    Role already exists"
}

$perms = @"
{
  "Version": "2012-10-17",
  "Statement": [
    {
      "Effect": "Allow",
      "Action": [
        "bedrock:InvokeModel",
        "bedrock:InvokeModelWithResponseStream"
      ],
      "Resource": "*"
    },
    {
      "Effect": "Allow",
      "Action": [
        "ecr:GetAuthorizationToken",
        "ecr:BatchCheckLayerAvailability",
        "ecr:BatchGetImage",
        "ecr:GetDownloadUrlForLayer"
      ],
      "Resource": "*"
    },
    {
      "Effect": "Allow",
      "Action": [
        "logs:CreateLogGroup",
        "logs:CreateLogStream",
        "logs:PutLogEvents",
        "logs:DescribeLogStreams",
        "xray:PutTraceSegments",
        "xray:PutTelemetryRecords",
        "cloudwatch:PutMetricData"
      ],
      "Resource": "*"
    }
  ]
}
"@
Set-Content -Path $permPath -Value $perms -Encoding ascii

aws iam put-role-policy --role-name $ROLE_NAME `
    --policy-name agentcore-rca-worker `
    --policy-document "file://$permPath" | Out-Null
Write-Host "    Policy attached"

# The IAM role takes a moment to propagate
Start-Sleep -Seconds 10

# ----------------------------------------------------------
# 4. Runtime create ya update
# ----------------------------------------------------------
Write-Host "`n>>> [4/5] AgentCore Runtime..."
$artifactPath = Join-Path $env:TEMP "agentcore-rca-artifact.json"
$netPath      = Join-Path $env:TEMP "agentcore-rca-network.json"

Set-Content -Path $artifactPath -Encoding ascii -Value @"
{"containerConfiguration":{"containerUri":"${ECR_URI}:$IMAGE_TAG"}}
"@
Set-Content -Path $netPath -Encoding ascii -Value '{"networkMode":"PUBLIC"}'

# NOTE: the JMESPath filter (?name=='x') is unreliable in PowerShell because of quoting,
# is unreliable, so the whole list is fetched and filtered in PowerShell instead.
$allRuntimes = aws bedrock-agentcore-control list-agent-runtimes --region $AWS_REGION --output json 2>$null | ConvertFrom-Json
$match = $allRuntimes.agentRuntimes | Where-Object { $_.agentRuntimeName -eq $RUNTIME_NAME }
$RUNTIME_ID = if ($match) { $match[0].agentRuntimeId } else { $null }

# GITHUB_TOKEN is passed as a runtime environment variable.
# Never bake it into the image: anyone with ECR pull access could read it.
$envPath = Join-Path $env:TEMP "agentcore-rca-env.json"
if ($env:GITHUB_TOKEN) {
    Set-Content -Path $envPath -Encoding ascii -Value "{`"GITHUB_TOKEN`":`"$($env:GITHUB_TOKEN)`"}"
    $ENV_ARG = @("--environment-variables", "file://$envPath")
    Write-Host "    GITHUB_TOKEN will be set on the runtime"
} else {
    $ENV_ARG = @()
    Write-Host "    WARNING: GITHUB_TOKEN is not set - compare will fail on a private repo" -ForegroundColor Yellow
    Write-Host "    To set it:  \$env:GITHUB_TOKEN = 'ghp_...'  then run again" -ForegroundColor Yellow
}

if ([string]::IsNullOrWhiteSpace($RUNTIME_ID) -or $RUNTIME_ID -eq "None") {
    Write-Host "    Creating new runtime..."
    aws bedrock-agentcore-control create-agent-runtime `
        --agent-runtime-name $RUNTIME_NAME `
        --agent-runtime-artifact "file://$artifactPath" `
        --network-configuration "file://$netPath" `
        --role-arn $ROLE_ARN `
        --region $AWS_REGION @ENV_ARG
} else {
    Write-Host "    Updating runtime: $RUNTIME_ID"
    aws bedrock-agentcore-control update-agent-runtime `
        --agent-runtime-id $RUNTIME_ID `
        --agent-runtime-artifact "file://$artifactPath" `
        --network-configuration "file://$netPath" `
        --role-arn $ROLE_ARN `
        --region $AWS_REGION @ENV_ARG
}
if ($LASTEXITCODE -ne 0) { Write-Host "Runtime create/update failed" -ForegroundColor Red; exit 1 }

# ----------------------------------------------------------
# 5. ARN print
# ----------------------------------------------------------
Write-Host "`n>>> [5/5] Done."
$allRuntimes = aws bedrock-agentcore-control list-agent-runtimes --region $AWS_REGION --output json | ConvertFrom-Json
$match = $allRuntimes.agentRuntimes | Where-Object { $_.agentRuntimeName -eq $RUNTIME_NAME }
$RUNTIME_ARN = if ($match) { $match[0].agentRuntimeArn } else { "NOT_FOUND" }

Write-Host ""
Write-Host "==============================================" -ForegroundColor Green
Write-Host "AGENTCORE_RUNTIME_ARN=$RUNTIME_ARN" -ForegroundColor Green
Write-Host "==============================================" -ForegroundColor Green
Write-Host "Add this ARN to the CircleCI context 'home-eks-context'."
