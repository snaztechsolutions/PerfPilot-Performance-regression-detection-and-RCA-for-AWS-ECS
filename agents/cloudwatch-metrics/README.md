# ECS CloudWatch Agent (multi-service)

Collects ECS and Application Load Balancer metrics from CloudWatch for one or
many services in a cluster, and returns them grouped per service.

## What changed from the single-service version

| | Before | Now |
|---|---|---|
| Services per invocation | One | Any number, up to `MAX_SERVICES` |
| Target group / LB ARNs | Supplied manually | Resolved automatically from the ECS API |
| CloudWatch calls | One per metric (120 for 20 services) | Batched, typically one call total |
| Response shape | Flat | Grouped per service |

Single-service payloads still work unchanged.

## Service selection

Four forms, in order of precedence.

**1. Explicit list with ARNs** - nothing is looked up.

```json
{
  "ecs_cluster_name": "prod-cluster",
  "services": [
    {"ecs_service_name": "svc-a", "target_group_arn": "arn:...", "load_balancer_arn": "arn:..."},
    {"ecs_service_name": "svc-b", "target_group_arn": "arn:...", "load_balancer_arn": "arn:..."}
  ]
}
```

**2. Names only** - ARNs resolved from ECS and ELB.

```json
{
  "ecs_cluster_name": "prod-cluster",
  "ecs_service_names": ["svc-a", "svc-b", "svc-c"]
}
```

**3. Single name** - backward compatible.

```json
{"ecs_cluster_name": "prod-cluster", "ecs_service_name": "svc-a"}
```

**4. Discovery** - every service in the cluster.

```json
{"ecs_cluster_name": "prod-cluster"}
```

Narrow a large cluster with a substring filter:

```json
{"ecs_cluster_name": "prod-cluster", "service_filter": ["checkout", "cart"]}
```

## Time window

```json
{
  "ecs_cluster_name": "prod-cluster",
  "start_time": "2026-01-15T20:00:00Z",
  "end_time": "2026-01-15T21:00:00Z",
  "period": 60
}
```

Defaults to the last 15 minutes. `period` is the granularity in seconds, minimum 60.

CloudWatch lags two to three minutes behind real time, so invoke a few minutes
after the window closes rather than the moment it ends.

## Response

```json
{
  "passed": true,
  "ecs_cluster": "prod-cluster",
  "service_count": 20,
  "query_count": 180,
  "window": {"start": "...", "end": "...", "period": 60},
  "services": {
    "checkout-api": {
      "service": "checkout-api",
      "running_count": 4,
      "desired_count": 4,
      "summary": {
        "CPUUtilization": 47.32,
        "MemoryUtilization": 61.5,
        "RequestCount": 128400,
        "TargetResponseTime": 0.2431,
        "HTTPCode_Target_4XX_Count": 12,
        "HTTPCode_Target_5XX_Count": 3
      },
      "metrics": {
        "CPUUtilization": {
          "datapoint_count": 60,
          "stats": {
            "Average": {"latest": 44.1, "min": 12.0, "max": 88.2, "avg": 47.32, "count": 60},
            "Maximum": {"latest": 61.0, "min": 20.1, "max": 94.0, "avg": 58.10, "count": 60}
          }
        }
      }
    }
  },
  "warnings": []
}
```

`summary` holds the headline number per metric. `metrics` holds the full
statistics for anything that needs a closer look.

## IAM permissions

Beyond the base ECR and logs blocks, the execution role needs:

```json
{
  "Sid": "MetricsAndDiscovery",
  "Effect": "Allow",
  "Action": [
    "cloudwatch:GetMetricData",
    "cloudwatch:GetMetricStatistics",
    "cloudwatch:ListMetrics",
    "ecs:ListServices",
    "ecs:DescribeServices",
    "elasticloadbalancing:DescribeTargetGroups"
  ],
  "Resource": "*"
}
```

The ECS and ELB actions are new. Without them, discovery fails and only
explicitly supplied ARNs work.

## Environment variables

All optional.

| Variable | Purpose |
|---|---|
| `DEFAULT_ECS_CLUSTER` | Cluster when the payload omits it |
| `DEFAULT_ECS_SERVICE` | Single service fallback. Leave empty to discover instead |
| `DEFAULT_PERIOD_SECONDS` | Defaults to 60 |
| `MAX_SERVICES` | Discovery cap, defaults to 100 |
| `AWS_REGION` | Defaults to `us-east-1` |

## Command line helper

`invoke.py` calls the runtime and prints a table.

```bash
pip install boto3

# Every service in the cluster
python invoke.py --runtime-arn arn:aws:bedrock-agentcore:... --cluster prod-cluster

# A specific test window
python invoke.py --runtime-arn ... --cluster prod-cluster \
    --start 2026-01-15T20:00:00Z --end 2026-01-15T21:00:00Z

# Named services, saving the full response
python invoke.py --runtime-arn ... --cluster prod-cluster \
    --services checkout-api,cart-service --out metrics.json
```

Output:

```
Cluster : prod-cluster
Window  : 2026-01-15T20:00:00+00:00  ->  2026-01-15T21:00:00+00:00
Services: 4   Queries: 36

Service                          CPU %     Mem %   Requests  Resp (s)     4XX     5XX
-------------------------------------------------------------------------------------
cart-service                     12.10     33.00      8,400    0.0412       0       0
checkout-api                     47.32     61.50    128,400    0.2431      12       3
search-api                       88.90     79.10     45,100      1.82     340   1,205
worker-no-alb                     3.40     18.20          -         -       -       -
```

## Build and push

```bash
export ACCOUNT=<your-account-id>
export REGION=us-east-1
export ECR_URI=$ACCOUNT.dkr.ecr.$REGION.amazonaws.com/ecs-cloudwatch-rca

aws ecr get-login-password --region $REGION \
  | docker login --username AWS --password-stdin $ACCOUNT.dkr.ecr.$REGION.amazonaws.com

docker run --rm --privileged tonistiigi/binfmt --install arm64
docker buildx create --name agentcore-builder --use 2>/dev/null || docker buildx use agentcore-builder

docker buildx build --platform linux/arm64 \
  -t "${ECR_URI}:$(date +%Y%m%d-%H%M%S)" \
  -t "${ECR_URI}:latest" \
  --push .
```

Then point the runtime at the new image. Omitting `--environment-variables`
leaves the existing values in place:

```bash
echo "{\"containerConfiguration\":{\"containerUri\":\"${ECR_URI}:latest\"}}" > artifact.json
echo '{"networkMode":"PUBLIC"}' > network.json

aws bedrock-agentcore-control update-agent-runtime \
  --agent-runtime-id <RUNTIME_ID> \
  --agent-runtime-artifact file://artifact.json \
  --network-configuration file://network.json \
  --role-arn arn:aws:iam::$ACCOUNT:role/<ROLE_NAME> \
  --region $REGION
```

## Notes

**Services without a load balancer.** Background workers have no target group,
so they return ECS metrics only. This appears as a warning, not an error.

**Empty ALB metrics.** CloudWatch does not publish `TargetResponseTime` or the
HTTP code counts for a period with no traffic. Empty values there while CPU and
memory return data is normal for an idle service.

**Scale.** Twenty services produces 180 queries, which fits in a single
CloudWatch call. The limit is 500 queries per call, so roughly 55 services
before a second call is needed. The code paginates automatically.

**Multiple clusters.** One cluster per invocation. Invoke once per cluster.
