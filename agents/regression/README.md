# Regression agent - AgentCore Runtime

## What it does

1. Reads the current metrics from Datadog (`speedcurve.lcp/cls/tti` plus `K6_METRIC_NAMES`)
2. Reads the baseline for `repo#ref` from DynamoDB
3. **First run for a ref** -> seeds the baseline and returns `regression: false`
4. **Later runs** -> compares against the baseline and flags a regression per the thresholds

**Important:** the metrics come from **Datadog**, not CloudWatch.
`cloudwatch_context` is only passed through so the RCA agent can use it.

## Deploy

```powershell
# Set the secrets first
$env:DATADOG_API_KEY = "..."
$env:DATADOG_APP_KEY = "..."
$env:DATADOG_SITE    = "datadoghq.com"   # must match your console host
$env:BASELINE_TABLE_NAME = "regression-baseline"

# Optional
$env:K6_METRIC_NAMES = "k6.http_req_duration.p95,k6.error_rate.pct"

.\deploy.ps1
```

The script also creates the DynamoDB table if it does not exist.

## Resetting the baseline

Take a new baseline, for example after an intentional performance change:

```powershell
$env:PROMOTE_BASELINE = "true"
# or set PROMOTE_BASELINE=true in the CircleCI context and run the job once
```

The next run seeds a fresh baseline.

## Changing thresholds

Two ways:

**A. Edit `config/regression_thresholds.yaml` and redeploy** - the file is baked into the image.

**B. Set a runtime environment variable** - no rebuild needed:

```powershell
$env:REGRESSION_THRESHOLDS_JSON = '{"metrics":{"speedcurve.lcp":{"relative_pct":25.0,"direction":"lower_is_better","abs_floor":0.01}}}'
.\deploy.ps1
```

## Where the secrets live

| Secret | Where |
|---|---|
| `DATADOG_API_KEY` | Runtime environment variable |
| `DATADOG_APP_KEY` | Runtime environment variable |
| `GITHUB_TOKEN` | On the RCA runtime; this agent does not need it |

No secret goes into the Docker image: anyone with pull access to the ECR
repository can read it.
