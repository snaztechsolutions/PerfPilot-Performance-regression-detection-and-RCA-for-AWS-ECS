# Deployment Steps

Follow these in order. Each step verifies before moving on.

Replace `<ACCOUNT>` with your AWS account ID throughout.

---

## Step 1 - Verify the folder

```bash
cd ecs-cloudwatch-multi
ls -la
ls -la agents_common/
```

Expected:

```
Dockerfile
requirements.txt
runtime_entry.py
ecs_cloudwatch_rca.py
invoke.py
build-push.sh
build-push.ps1
iam-policy.json
trust-policy.json
README.md
DEPLOY.md
.dockerignore
.gitignore
agents_common/__init__.py
agents_common/otel_setup.py
```

`agents_common/__init__.py` is empty but required. Zip extraction sometimes
drops empty files, and without it the container fails on startup with
`ModuleNotFoundError`. If missing:

```bash
touch agents_common/__init__.py
```

Confirm `requirements.txt` contains exactly two lines:

```bash
cat requirements.txt
```

```
bedrock-agentcore
boto3>=1.39.0
```

---

## Step 2 - Verify tools and credentials

```bash
docker --version
docker info
aws sts get-caller-identity
```

`docker info` must connect to the daemon. Start Docker Desktop if it does not.

Check the `Account` field matches the account you intend to deploy to. A
20 minute build followed by a push to the wrong registry is avoidable.

On Windows, if `docker` is not found but Docker Desktop is installed:

```powershell
$env:PATH += ";C:\Program Files\Docker\Docker\resources\bin"
```

---

## Step 3 - Build and push

```bash
./build-push.sh <ACCOUNT>
```

Or on Windows:

```powershell
.\build-push.ps1 -Account <ACCOUNT>
```

The script creates the ECR repository if needed, authenticates, sets up ARM64
emulation, then builds and pushes. It creates nothing else.

Takes 10 to 20 minutes on an x86 machine because of the emulation, two to
three on ARM.

The script prints the image URI at the end. Note it down.

---

## Step 4 - Verify the image architecture

```bash
docker manifest inspect <ACCOUNT>.dkr.ecr.us-east-1.amazonaws.com/ecs-cloudwatch-rca:latest \
  | grep architecture
```

Must print `arm64`. If it prints `amd64`, the platform flag did not take effect
and the runtime will reject the image in Step 6 with an error that does not
name the cause.

---

## Step 5 - Create the IAM role

Edit `trust-policy.json` and replace both instances of
`REPLACE_WITH_ACCOUNT_ID` with your account ID.

```bash
aws iam create-role \
  --role-name AgentCoreCloudWatchRcaRole \
  --assume-role-policy-document file://trust-policy.json

aws iam put-role-policy \
  --role-name AgentCoreCloudWatchRcaRole \
  --policy-name agentcore-cloudwatch \
  --policy-document file://iam-policy.json
```

If your organisation requires a permissions boundary, create the role through
the IAM console instead so it can be selected during creation.

The policy grants four things: ECR authentication, ECR pull, metrics and
service discovery, and logging.

Note on `ecr:GetAuthorizationToken`: it sits in its own statement on
`Resource: "*"` because it does not support resource-level scoping. It fetches
a token for the registry as a whole rather than acting on a repository, so
there is no ARN to point it at. Merging it into a scoped statement leaves it
silently inactive and produces an access denied error in Step 6.

Verify:

```bash
aws iam get-role-policy \
  --role-name AgentCoreCloudWatchRcaRole \
  --policy-name agentcore-cloudwatch
```

---

## Step 6 - Create the runtime

```bash
export ACCOUNT=<ACCOUNT>
export REGION=us-east-1
export ECR_URI=$ACCOUNT.dkr.ecr.$REGION.amazonaws.com/ecs-cloudwatch-rca

echo "{\"containerConfiguration\":{\"containerUri\":\"${ECR_URI}:latest\"}}" > artifact.json
echo '{"networkMode":"PUBLIC"}' > network.json

aws bedrock-agentcore-control create-agent-runtime \
  --agent-runtime-name ecs_cloudwatch_rca_runtime \
  --agent-runtime-artifact file://artifact.json \
  --network-configuration file://network.json \
  --role-arn arn:aws:iam::$ACCOUNT:role/AgentCoreCloudWatchRcaRole \
  --region $REGION
```

Or through the console: Bedrock > AgentCore > Runtime > Create runtime.

| Field | Value |
|---|---|
| Name | `ecs_cloudwatch_rca_runtime` |
| Container URI | Your image URI |
| Execution role | `AgentCoreCloudWatchRcaRole` |
| Network mode | Public |
| Authorization | IAM |

The response includes `agentRuntimeArn` and `agentRuntimeId`. Note both.

---

## Step 7 - Environment variables

All optional. Set them only if you want defaults.

| Variable | Purpose |
|---|---|
| `DEFAULT_ECS_CLUSTER` | Cluster when the payload omits it |
| `DEFAULT_ECS_SERVICE` | Single service fallback |
| `DEFAULT_PERIOD_SECONDS` | Defaults to 60 |
| `MAX_SERVICES` | Discovery cap, defaults to 100 |

Leaving `DEFAULT_ECS_SERVICE` empty is recommended. The agent then discovers
every service in the cluster rather than defaulting to one.

To set them:

```bash
echo '{"DEFAULT_ECS_CLUSTER":"prod-cluster","MAX_SERVICES":"100"}' > env.json

aws bedrock-agentcore-control update-agent-runtime \
  --agent-runtime-id <RUNTIME_ID> \
  --agent-runtime-artifact file://artifact.json \
  --network-configuration file://network.json \
  --environment-variables file://env.json \
  --role-arn arn:aws:iam::$ACCOUNT:role/AgentCoreCloudWatchRcaRole \
  --region $REGION
```

---

## Step 8 - Wait for READY

```bash
aws bedrock-agentcore-control get-agent-runtime \
  --agent-runtime-id <RUNTIME_ID> \
  --region $REGION \
  --query "{Status:status,Version:agentRuntimeVersion}" \
  --output json
```

Takes one to two minutes.

---

## Step 9 - Test

Start with one service to confirm the basics work:

```json
{
  "ecs_cluster_name": "<your-cluster>",
  "ecs_service_names": ["<one-service>"],
  "period": 60
}
```

Then discovery across the whole cluster:

```json
{
  "ecs_cluster_name": "<your-cluster>",
  "period": 60
}
```

Or with the command line helper:

```bash
pip install boto3

python invoke.py \
  --runtime-arn <RUNTIME_ARN> \
  --cluster <your-cluster>
```

Expected output:

```
Cluster : prod-cluster
Window  : 2026-01-15T20:00:00+00:00  ->  2026-01-15T21:00:00+00:00
Services: 20   Queries: 180

Service                          CPU %     Mem %   Requests  Resp (s)     4XX     5XX
-------------------------------------------------------------------------------------
cart-service                     12.10     33.00      8,400    0.0412       0       0
checkout-api                     47.32     61.50    128,400    0.2431      12       3
...
```

---

## Step 10 - Capture a test window

During or after a load test, pass the window explicitly:

```bash
python invoke.py \
  --runtime-arn <RUNTIME_ARN> \
  --cluster <your-cluster> \
  --start 2026-01-15T20:00:00Z \
  --end 2026-01-15T21:00:00Z \
  --out results.json
```

CloudWatch lags two to three minutes behind real time, so invoke a few minutes
after the window closes rather than the moment it ends.

`--out` writes the full JSON alongside the table, which is useful for keeping
a record across multiple test runs.

---

## Troubleshooting

| Symptom | Cause | Fix |
|---|---|---|
| ECR login returns 400 on Windows | PowerShell pipe encoding | Use `build-push.ps1`, which handles this |
| Build fails on `pip install` | Stray line in `requirements.txt` | Check every line is a package name |
| Access denied validating ECR URI | Role missing ECR permissions | Confirm `EcrAuth` is a separate statement on `Resource: "*"` |
| Runtime rejects the image | Not `linux/arm64` | Check with `docker manifest inspect`, rebuild |
| `ecs_cluster_name is required` | Cluster missing from payload and defaults | Pass it in the payload |
| `no services found in cluster` | Wrong cluster name, or empty cluster | Check `aws ecs list-services --cluster <name>` |
| `AccessDenied` on `ListServices` | Role missing discovery permissions | Add the `MetricsAndDiscovery` block |
| A service returns no datapoints | Service not running, or wrong window | Check the service is active and the window covers the test |
| ALB metrics empty, ECS metrics present | No traffic in the window, or no target group | Normal for an idle service or a background worker |

### Logs

```bash
aws logs describe-log-groups \
  --log-group-name-prefix /aws/bedrock-agentcore --region $REGION

aws logs tail <LOG_GROUP_NAME> --since 3600 --region $REGION
```
