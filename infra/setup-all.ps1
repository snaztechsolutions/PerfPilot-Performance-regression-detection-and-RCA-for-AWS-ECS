# ==========================================================
# setup-all.ps1
#
# One script that checks the whole setup and creates whatever is missing.
# After the cluster has been deleted, just run this.
#
# It is idempotent: anything that already exists is left alone, so it is
# safe to run as often as you like.
#
# Usage:
#   Set-ExecutionPolicy -Scope Process -ExecutionPolicy Bypass
#   .\setup-all.ps1
#
#   # to update the GitHub token as well:
#   .\setup-all.ps1 -GithubToken "ghp_xxxx"
#
#   # check only, create nothing:
#   .\setup-all.ps1 -CheckOnly
# ==========================================================

param(
    [string]$GithubToken = "",
    [switch]$CheckOnly
)

$ErrorActionPreference = "Continue"
$ProgressPreference    = "SilentlyContinue"

# ---------------- Config ----------------
$R           = "us-east-1"
$ACCOUNT     = "123456789012"

$ECS_CLUSTER = "test-ecs-cluster"
$ECS_SERVICE = "service-a"
$TASK_DEF    = "service-a:1"
$CONTAINER   = "service-a"
$PORT        = 3000

$ALB_NAME    = "ecs-test-alb"
$TG_NAME     = "ecs-test-tg"
$ALB_SG      = "sg-aaaaaaaaaaaaaaaaa"
$SVC_SG      = "sg-bbbbbbbbbbbbbbbbb"
$SUB1        = "subnet-aaaaaaaaaaaaaaaaa"
$SUB2        = "subnet-bbbbbbbbbbbbbbbbb"
$VPC         = "vpc-xxxxxxxxxxxxxxxxx"

$EKS_CLUSTER = "my_cluster"
$CI_ROLE     = "arn:aws:iam::123456789012:role/circleci-eks-oidc-role"

$CW_RUNTIME  = "ecs_cloudwatch_rca_runtime"
$RCA_RUNTIME = "rca_worker_runtime"
$RCA_ROLE    = "arn:aws:iam::123456789012:role/AgentCoreRcaWorkerRole"

# ---------------- Helpers ----------------
$script:issues = @()

function Section($t) { Write-Host "`n>>> $t" -ForegroundColor Cyan }
function Ok($t)      { Write-Host "    [OK]      $t" -ForegroundColor Green }
function Made($t)    { Write-Host "    [CREATED] $t" -ForegroundColor Yellow }
function Warn($t)    { Write-Host "    [WARN]    $t" -ForegroundColor Yellow; $script:issues += $t }
function Fail($t)    { Write-Host "    [MISSING] $t" -ForegroundColor Red;    $script:issues += $t }
function Skip($t)    { Write-Host "    [SKIP]    $t (CheckOnly mode)" -ForegroundColor DarkGray }

Write-Host "==============================================" -ForegroundColor Cyan
Write-Host " Perf pipeline setup" -ForegroundColor Cyan
if ($CheckOnly) { Write-Host " MODE: check only - nothing will be created" -ForegroundColor Yellow }
Write-Host "==============================================" -ForegroundColor Cyan

# ==========================================================
# 0. Pre-flight
# ==========================================================
Section "[0/9] AWS credentials"
$who = aws sts get-caller-identity --query "Arn" --output text 2>$null
if ([string]::IsNullOrWhiteSpace($who)) {
    Fail "AWS credentials are not working - run 'aws configure'"
    exit 1
}
Ok $who

# ==========================================================
# 1. ECS cluster
# ==========================================================
Section "[1/9] ECS cluster"
$st = aws ecs describe-clusters --clusters $ECS_CLUSTER --region $R --query "clusters[0].status" --output text 2>$null
if ($st -eq "ACTIVE") {
    Ok $ECS_CLUSTER
} elseif ($CheckOnly) {
    Skip "create cluster $ECS_CLUSTER"
} else {
    aws ecs create-cluster --cluster-name $ECS_CLUSTER --region $R | Out-Null
    Made $ECS_CLUSTER
}

# ==========================================================
# 2. Does the task definition exist?
# ==========================================================
Section "[2/9] Task definition"
$td = aws ecs describe-task-definition --task-definition $TASK_DEF --region $R --query "taskDefinition.taskDefinitionArn" --output text 2>$null
if ([string]::IsNullOrWhiteSpace($td) -or $td -eq "None") {
    Fail "$TASK_DEF not found - the service cannot be created"
} else {
    Ok $TASK_DEF
    $img = aws ecs describe-task-definition --task-definition $TASK_DEF --region $R --query "taskDefinition.containerDefinitions[0].image" --output text
    Write-Host "    image: $img" -ForegroundColor DarkGray
}

# ==========================================================
# 3. Target group
# ==========================================================
Section "[3/9] Target group"
$TG = aws elbv2 describe-target-groups --names $TG_NAME --region $R --query "TargetGroups[0].TargetGroupArn" --output text 2>$null

if ([string]::IsNullOrWhiteSpace($TG) -or $TG -eq "None") {
    if ($CheckOnly) {
        Skip "create target group $TG_NAME"
    } else {
        $TG = aws elbv2 create-target-group --name $TG_NAME `
                --protocol HTTP --port $PORT --vpc-id $VPC --target-type ip `
                --health-check-path /health --health-check-protocol HTTP `
                --matcher HttpCode=200 `
                --region $R --query "TargetGroups[0].TargetGroupArn" --output text
        Made $TG_NAME
    }
} else {
    Ok $TG_NAME
}
if ($TG) { Write-Host "    $TG" -ForegroundColor DarkGray }

# ==========================================================
# 4. ALB + listener
# ==========================================================
Section "[4/9] Load balancer"
$LB = aws elbv2 describe-load-balancers --names $ALB_NAME --region $R --query "LoadBalancers[0].LoadBalancerArn" --output text 2>$null

if ([string]::IsNullOrWhiteSpace($LB) -or $LB -eq "None") {
    if ($CheckOnly) {
        Skip "create ALB $ALB_NAME"
    } else {
        $LB = aws elbv2 create-load-balancer --name $ALB_NAME `
                --subnets $SUB1 $SUB2 --security-groups $ALB_SG `
                --scheme internet-facing --type application `
                --region $R --query "LoadBalancers[0].LoadBalancerArn" --output text
        Made $ALB_NAME

        aws elbv2 modify-load-balancer-attributes --load-balancer-arn $LB `
            --attributes Key=deletion_protection.enabled,Value=true --region $R | Out-Null
        Write-Host "    deletion protection ON" -ForegroundColor DarkGray
    }
} else {
    Ok $ALB_NAME
    $prot = aws elbv2 describe-load-balancer-attributes --load-balancer-arn $LB --region $R `
              --query "Attributes[?Key=='deletion_protection.enabled'].Value | [0]" --output text
    if ($prot -ne "true" -and -not $CheckOnly) {
        aws elbv2 modify-load-balancer-attributes --load-balancer-arn $LB `
            --attributes Key=deletion_protection.enabled,Value=true --region $R | Out-Null
        Write-Host "    deletion protection ON kar di" -ForegroundColor Yellow
    }
}

$DNS = ""
if ($LB -and $LB -ne "None") {
    Write-Host "    $LB" -ForegroundColor DarkGray
    $DNS = aws elbv2 describe-load-balancers --load-balancer-arns $LB --region $R --query "LoadBalancers[0].DNSName" --output text

    $lsn = aws elbv2 describe-listeners --load-balancer-arn $LB --region $R --output json 2>$null | ConvertFrom-Json
    if ($lsn.Listeners.Count -gt 0) {
        Ok "listener port 80"
    } elseif ($CheckOnly) {
        Skip "create listener"
    } else {
        aws elbv2 create-listener --load-balancer-arn $LB --protocol HTTP --port 80 `
            --default-actions "Type=forward,TargetGroupArn=$TG" --region $R | Out-Null
        Made "listener port 80"
    }
}

# ==========================================================
# 5. ECS service
# ==========================================================
Section "[5/9] ECS service"
$svc = aws ecs describe-services --cluster $ECS_CLUSTER --services $ECS_SERVICE --region $R --query "services[0].status" --output text 2>$null

if ($svc -eq "ACTIVE") {
    $run  = aws ecs describe-services --cluster $ECS_CLUSTER --services $ECS_SERVICE --region $R --query "services[0].runningCount" --output text
    $want = aws ecs describe-services --cluster $ECS_CLUSTER --services $ECS_SERVICE --region $R --query "services[0].desiredCount" --output text
    Ok "$ECS_SERVICE (running $run / desired $want)"

    if ($want -eq "0" -and -not $CheckOnly) {
        aws ecs update-service --cluster $ECS_CLUSTER --service $ECS_SERVICE --desired-count 1 --region $R | Out-Null
        Write-Host "    desiredCount was 0 - set to 1" -ForegroundColor Yellow
    }
} elseif ($CheckOnly) {
    Skip "create service $ECS_SERVICE"
} else {
    $svcPath = Join-Path $env:TEMP "svc.json"
    Set-Content -Path $svcPath -Encoding ascii -Value @"
{
  "cluster": "$ECS_CLUSTER",
  "serviceName": "$ECS_SERVICE",
  "taskDefinition": "$TASK_DEF",
  "desiredCount": 1,
  "launchType": "FARGATE",
  "loadBalancers": [{
    "targetGroupArn": "$TG",
    "containerName": "$CONTAINER",
    "containerPort": $PORT
  }],
  "networkConfiguration": {
    "awsvpcConfiguration": {
      "subnets": ["$SUB1", "$SUB2"],
      "securityGroups": ["$SVC_SG"],
      "assignPublicIp": "ENABLED"
    }
  },
  "healthCheckGracePeriodSeconds": 60
}
"@
    aws ecs create-service --cli-input-json "file://$svcPath" --region $R | Out-Null
    if ($LASTEXITCODE -eq 0) {
        Made $ECS_SERVICE
        Write-Host "    waiting for it to stabilise (2-3 min)..." -ForegroundColor DarkGray
        aws ecs wait services-stable --cluster $ECS_CLUSTER --services $ECS_SERVICE --region $R 2>$null
    } else {
        Fail "service create failed"
    }
}

# target health
if ($TG -and $TG -ne "None") {
    $h = aws elbv2 describe-target-health --target-group-arn $TG --region $R --query "TargetHealthDescriptions[0].TargetHealth.State" --output text 2>$null
    if ($h -eq "healthy")      { Ok "target healthy" }
    elseif ($h -eq "initial")  { Warn "target is 'initial' - it should be healthy in 1-2 min" }
    else                       { Warn "target state = $h" }
}

# ==========================================================
# 6. EKS access entry
# ==========================================================
Section "[6/9] EKS access entry"
$eks = aws eks describe-cluster --name $EKS_CLUSTER --region $R --query "cluster.status" --output text 2>$null

if ($eks -ne "ACTIVE") {
    Fail "EKS cluster '$EKS_CLUSTER' not found (status: $eks) - the k6 job will fail"
} else {
    Ok "cluster $EKS_CLUSTER ACTIVE"
    $entries = aws eks list-access-entries --cluster-name $EKS_CLUSTER --region $R --output json 2>$null | ConvertFrom-Json
    if ($entries.accessEntries -contains $CI_ROLE) {
        Ok "CircleCI access entry"
    } elseif ($CheckOnly) {
        Skip "create access entry"
    } else {
        aws eks create-access-entry --cluster-name $EKS_CLUSTER --principal-arn $CI_ROLE --type STANDARD --region $R | Out-Null
        aws eks associate-access-policy --cluster-name $EKS_CLUSTER --principal-arn $CI_ROLE `
            --policy-arn arn:aws:eks::aws:cluster-access-policy/AmazonEKSClusterAdminPolicy `
            --access-scope type=cluster --region $R | Out-Null
        Made "CircleCI access entry"
    }
}

# ==========================================================
# 7. AgentCore runtimes
# ==========================================================
Section "[7/9] AgentCore runtimes"
$all = aws bedrock-agentcore-control list-agent-runtimes --region $R --output json 2>$null | ConvertFrom-Json

$cw  = $all.agentRuntimes | Where-Object { $_.agentRuntimeName -eq $CW_RUNTIME }
$rca = $all.agentRuntimes | Where-Object { $_.agentRuntimeName -eq $RCA_RUNTIME }

$CW_ARN  = ""
$RCA_ARN = ""
$RCA_ID  = ""

if ($cw) {
    $CW_ARN = $cw[0].agentRuntimeArn
    Ok "$CW_RUNTIME (v$($cw[0].agentRuntimeVersion), $($cw[0].status))"
} else {
    Fail "$CW_RUNTIME not found - run agents\cloudwatch-metrics\build-push.ps1"
}

if ($rca) {
    $RCA_ARN = $rca[0].agentRuntimeArn
    $RCA_ID  = $rca[0].agentRuntimeId
    Ok "$RCA_RUNTIME (v$($rca[0].agentRuntimeVersion), $($rca[0].status))"
} else {
    Fail "$RCA_RUNTIME not found - run agents\rca\deploy.ps1"
}

# ==========================================================
# 8. GitHub token (only when -GithubToken was supplied)
# ==========================================================
Section "[8/9] GitHub token"
if ([string]::IsNullOrWhiteSpace($GithubToken)) {
    Write-Host "    No token supplied - skipping" -ForegroundColor DarkGray
    Write-Host "    To update it:  .\setup-all.ps1 -GithubToken 'ghp_xxxx'" -ForegroundColor DarkGray
} elseif ($CheckOnly) {
    Skip "update GITHUB_TOKEN"
} elseif ([string]::IsNullOrWhiteSpace($RCA_ID)) {
    Fail "the RCA runtime does not exist - the token cannot be set"
} else {
    $img = aws bedrock-agentcore-control get-agent-runtime --agent-runtime-id $RCA_ID --region $R `
             --query "agentRuntimeArtifact.containerConfiguration.containerUri" --output text

    $a = Join-Path $env:TEMP "ac-art.json"
    $n = Join-Path $env:TEMP "ac-net.json"
    $e = Join-Path $env:TEMP "ac-env.json"

    Set-Content $a -Encoding ascii -Value "{`"containerConfiguration`":{`"containerUri`":`"$img`"}}"
    Set-Content $n -Encoding ascii -Value '{"networkMode":"PUBLIC"}'
    Set-Content $e -Encoding ascii -Value "{`"GITHUB_TOKEN`":`"$GithubToken`"}"

    aws bedrock-agentcore-control update-agent-runtime `
        --agent-runtime-id $RCA_ID `
        --agent-runtime-artifact "file://$a" `
        --network-configuration "file://$n" `
        --environment-variables "file://$e" `
        --role-arn $RCA_ROLE `
        --region $R | Out-Null

    Remove-Item $a, $n, $e -ErrorAction SilentlyContinue

    if ($LASTEXITCODE -eq 0) { Made "GITHUB_TOKEN updated (nayi version banegi, ~2 min)" }
    else { Fail "token update failed" }
}

# ==========================================================
# 9. Warm-up traffic
# ==========================================================
Section "[9/9] Warm-up traffic"
if ($CheckOnly) {
    Skip "send traffic"
} elseif ($DNS -and $h -eq "healthy") {
    1..100 | ForEach-Object { curl.exe -s -o NUL "http://$DNS/health" }
    Ok "sent 100 requests - metrics should appear in CloudWatch within 5 min"
} else {
    Write-Host "    target is not healthy - skipping the traffic check" -ForegroundColor DarkGray
}

# ==========================================================
# Summary
# ==========================================================
Write-Host "`n==============================================" -ForegroundColor Green
Write-Host " CIRCLECI CONTEXT VALUES" -ForegroundColor Green
Write-Host "==============================================" -ForegroundColor Green
Write-Host ""
Write-Host "ECS_CLUSTER_NAME          = $ECS_CLUSTER"
Write-Host "ECS_SERVICE_NAME          = $ECS_SERVICE"
Write-Host "TARGET_GROUP_ARN          = $TG"
Write-Host "LOAD_BALANCER_ARN         = $LB"
Write-Host "EKS_CLUSTER_NAME          = $EKS_CLUSTER"
Write-Host "AWS_REGION                = $R"
Write-Host "AGENTCORE_RUNTIME_ARN     = $CW_ARN"
Write-Host "RCA_AGENTCORE_RUNTIME_ARN = $RCA_ARN"
Write-Host ""
Write-Host "k6 script ALB_URL         = http://$DNS" -ForegroundColor Cyan
Write-Host ""

Set-Content -Path ".\pipeline.env" -Encoding ascii -Value @"
ECS_CLUSTER_NAME=$ECS_CLUSTER
ECS_SERVICE_NAME=$ECS_SERVICE
TARGET_GROUP_ARN=$TG
LOAD_BALANCER_ARN=$LB
EKS_CLUSTER_NAME=$EKS_CLUSTER
AWS_REGION=$R
AGENTCORE_RUNTIME_ARN=$CW_ARN
RCA_AGENTCORE_RUNTIME_ARN=$RCA_ARN
ALB_URL=http://$DNS
"@
Write-Host "Saved to pipeline.env." -ForegroundColor Green

if ($script:issues.Count -gt 0) {
    Write-Host "`n---------- DHYAN DEIN ----------" -ForegroundColor Yellow
    $script:issues | ForEach-Object { Write-Host "  - $_" -ForegroundColor Yellow }
} else {
    Write-Host "`nEverything checks out. You can run the pipeline." -ForegroundColor Green
}

Write-Host ""
Write-Host "To save cost, do NOT delete the ALB - run this instead:" -ForegroundColor DarkGray
Write-Host "  aws ecs update-service --cluster $ECS_CLUSTER --service $ECS_SERVICE --desired-count 0 --region $R" -ForegroundColor DarkGray
