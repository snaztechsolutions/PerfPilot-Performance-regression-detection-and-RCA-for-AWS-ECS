<div align="center">

<img src="docs/banner.png" alt="PerfPilot" width="820">

# PerfPilot

### Autonomous performance regression detection and root-cause analysis for AWS ECS

Three serverless AI agents on **Amazon Bedrock AgentCore Runtime** that run your load test, sweep every service's metrics, compare them against a stored baseline, and tell you **which commit broke it** — without anyone watching the pipeline.

[![AWS](https://img.shields.io/badge/AWS-Bedrock%20AgentCore-FF9900?logo=amazonaws&logoColor=white)](https://aws.amazon.com/bedrock/agentcore/)
[![CircleCI](https://img.shields.io/badge/CI-CircleCI-343434?logo=circleci&logoColor=white)](https://circleci.com/)
[![k6](https://img.shields.io/badge/Load-k6%20on%20EKS-7D64FF?logo=k6&logoColor=white)](https://k6.io/)
[![Python](https://img.shields.io/badge/Python-3.11-3776AB?logo=python&logoColor=white)](https://www.python.org/)
[![Platform](https://img.shields.io/badge/container-linux%2Farm64-0B7285)](#)
[![License](https://img.shields.io/badge/License-MIT-green.svg)](LICENSE)

</div>

---

## See it work

![PerfPilot demo](docs/demo.gif)

<div align="center">

**[▶ Watch at full resolution (1080p, 1:26)](docs/demo.mp4)**

</div>

One commit lowers a Redis cache TTL from 3600s to 30s. Nobody notices at review
time. The video follows what happens after it is pushed — and ends with the
pipeline naming that commit, 1 minute 26 seconds later.

### What you are watching

| Time | Stage | What happens on screen |
|---|---|---|
| `0:16` | **Trigger** | `git log` shows the new commit, `git diff` shows the one-line TTL change, and `git push` fires the CircleCI workflow. |
| `0:27` | **Load test** | k6 drives 10 virtual users at the service for 18 seconds. Its live progress bar, the request counter and the final `http_req_duration` / `error_rate` summary are the real thing. |
| `0:45` | **Observe** | `invoke.py` calls the CloudWatch agent over the AgentCore contract. It discovers **20 ECS services**, resolves 18 target groups and returns CPU, memory, requests, response time and 4XX/5XX for every one of them — **170 metric queries in a single API call, in half a second.** `checkout-api` is the only row that looks wrong. The two rows showing `-` are workers with no load balancer. |
| `0:57` | **Detect** | The regression agent fetches the window's metrics, reads the baseline stored for `acme/checkout-api#main`, and applies the per-metric thresholds. Five of five breach: p95 **37.7 ms → 105.6 ms**, average **21.2 → 66.7 ms**, error rate **0 → 1.25 %**, throughput **181 → 99 rps**. |
| `1:08` | **Explain** | The RCA agent compares the two SHAs, pulls the changed files, and returns the verdict: the cache TTL edit in `src/cache/redis_client.ts`, with the evidence chain and a recommended fix. `github_error: null`. |

<details>
<summary><b>Stage 1 — the commit that starts it</b> (click to expand)</summary>

<br>

![Push and pipeline trigger](docs/pipeline-trigger.png)

Two files, one real line of change: `CACHE_TTL_SECONDS = 3600` becomes `30`.
Nothing in the diff looks expensive, which is exactly the kind of change that
gets through review and turns into a performance incident later.

</details>

<details>
<summary><b>Stage 2 — the load test</b> (click to expand)</summary>

<br>

![k6 load test](docs/k6-load-test.png)

Real k6, real progress bar, real counters. In the pipeline this runs as a pod on
EKS against the ALB and pushes its results to Datadog; in the sandbox it runs
locally against the same script. The two runs the video compares are 18 seconds
each: one against a healthy service, one after the TTL change.

</details>

<details>
<summary><b>Stage 3 — one API call for twenty services</b> (click to expand)</summary>

<br>

![Multi-service metrics](docs/cloudwatch-multi-service.png)

A naive collector issues one `GetMetricStatistics` per metric per service: 20
services × up to 9 metrics is 170+ calls. PerfPilot packs them all into one
`GetMetricData` request. The 500-query limit leaves room for roughly 55 services
per call, and anything larger is split automatically.

</details>

<details>
<summary><b>Stage 4 — the regression verdict</b> (click to expand)</summary>

<br>

![Regression detection](docs/regression-detect.png)

The baseline key is `repo#ref`, so `main` and a feature branch never contaminate
each other. The first run on a new ref seeds the baseline instead of failing the
build. The `speedcurve.*` warnings at the bottom are expected here: the
front-end job is not running in the sandbox.

</details>

<details>
<summary><b>Stage 5 — the root cause</b> (click to expand)</summary>

<br>

![Root cause analysis](docs/root-cause-analysis.png)

Not just an alert. The agent returns the suspect commit, the files it touched,
the reasoning that connects them to the metrics, and a concrete fix — structured
JSON, ready to post to CircleCI artifacts, Slack or Teams.

</details>

### How much of this is real

Every terminal in the recording is a real session, captured with `asciinema`.
Nothing is typed out by an animation.

| Real | Local stand-in |
|---|---|
| All three agents' source, unmodified | The AWS APIs ([moto](https://github.com/getmoto/moto) server) |
| The AgentCore HTTP contract (`POST /invocations`, `GET /ping`) | The Datadog query API |
| Every boto3 call and its response | The GitHub compare API — which answers from a real local git repo |
| The k6 run and every number it produced | The Bedrock model endpoint |
| The git history the RCA agent correlates | |
| The comparison engine and the thresholds | |

The agents are not patched for any of this. They are pointed at the stand-ins
using the environment variables they already support — `AWS_ENDPOINT_URL`,
`GITHUB_API_URL`, `DATADOG_SITE`.

**You can reproduce the whole run on one machine, with no AWS account and no
SaaS keys:** see [`demo/`](demo/). The `.cast` files are in `demo/casts/`, so
`asciinema play demo/casts/s3_cw.cast` replays a stage without starting anything.

---

## The problem

A nightly k6 run tells you response time went up. It does not tell you **which of your twenty ECS services** got slower, **whether that is worse than yesterday**, or **which commit did it**. Somebody has to open CloudWatch, open Datadog, open the git log, and stitch the three together by hand — usually the morning after.

PerfPilot does that stitching automatically, as a step inside the pipeline that ran the test.

## What it does

| Stage | Agent | What happens |
|---|---|---|
| **Observe** | `cloudwatch-metrics` | Discovers every ECS service in a cluster, resolves its ALB target group, and pulls CPU, memory, request count, response time and 4XX/5XX for all of them — batched into a single `GetMetricData` call. |
| **Detect** | `regression` | Pulls the k6 and application metrics for the test window from Datadog, compares each one against the baseline stored in DynamoDB for `repo#ref`, applies per-metric thresholds, and returns a pass/fail verdict. |
| **Explain** | `rca` | Takes the failing metrics and the test window, correlates them with commits, changed files and deploy times, and returns a ranked root-cause report with evidence and a recommended fix. |

All three run as containers on **Bedrock AgentCore Runtime** — no Lambda size or timeout limits, no API Gateway, no servers to keep alive.

---

## Architecture

![Architecture](docs/architecture.png)

```
  git push
     │
     ▼
  CircleCI workflow: performance-tests
     │
     ├── 1  run-k6-on-eks ............ k6 pod on EKS drives load at the ALB
     │                                 results pushed to Datadog
     ├── 2  speedcurve-trigger ....... front-end timings
     ├── 3  collect-cloudwatch-metrics ──► AgentCore: cloudwatch-metrics agent
     │                                 N services, 1 CloudWatch API call
     └── 4  regression-and-rca
            ├── step A ──────────────► AgentCore: regression agent
            │                          Datadog window vs DynamoDB baseline
            └── step B ──────────────► AgentCore: rca agent
                                       commits + metrics ──► root cause
```

Each agent is an independent `linux/arm64` image in ECR, serving `POST /invocations` and `GET /ping` on port 8080 — the AgentCore Runtime contract. The CI jobs call them with `bedrock-agentcore:InvokeAgentRuntime`, so CI holds no analysis logic of its own.

---

## Highlights

**One API call for the whole cluster.** A naive collector issues one `GetMetricStatistics` per metric per service — 20 services is 170+ calls. PerfPilot packs them all into one `GetMetricData` request (the 500-query limit gives headroom to roughly 55 services per call) and splits automatically beyond that.

**Zero-config service discovery.** Give it a cluster name and it finds the services, describes them in batches of 10, resolves their target groups in batches of 20, and reports which ones have no load balancer. Pass `services`, `ecs_service_names`, or a `service_filter` substring list when you want a subset.

**Baselines that belong to a branch.** The baseline key is `repo#ref`, so `main` and a feature branch never contaminate each other. First run on a new ref seeds the baseline instead of failing the build.

**Root cause, not just an alert.** The RCA agent returns structured JSON — suspect commit, changed files, deploy timestamp, the evidence chain, and a concrete recommendation — ready to post to CircleCI artifacts, Slack or Teams.

**On-demand analysis for any window.** The agents are not tied to the pipeline. Invoke them directly with an arbitrary `start`/`end` to analyse last night's 12am–4am run, or to compare it against yesterday morning.

---

## Repository layout

```
agents/
  cloudwatch-metrics/     multi-service ECS + ALB metrics collector
    ecs_cloudwatch_rca.py   collector logic (discovery, batching, summaries)
    runtime_entry.py        AgentCore entrypoint (POST /invocations, GET /ping)
    invoke.py               CLI: invoke the runtime (or a local container) and print a table
    Dockerfile              linux/arm64, port 8080
    build-push.sh / .ps1    ECR create, login, buildx, push
    iam-policy.json         execution-role policy
    DEPLOY.md               ten-step deployment guide
  regression/             Datadog vs DynamoDB baseline comparison
  rca/                    commit and metric correlation
ci/
  config.yml              CircleCI workflow (4 jobs)
  detect_regression.py    invokes the regression runtime
  run_rca.py              invokes the RCA runtime
infra/
  terraform/              VPC, ECS cluster, ALB, target group, DynamoDB, IAM
  setup-all.ps1           idempotent script version of the same
demo/                   reproducible sandbox the demo video was recorded against
  target_app.py           the service under test
  load.js                 the k6 script
  seed_aws.py             VPC, ALB, 20 ECS services and their metrics
  stubs.py / dd_api.py    local stand-ins for the GitHub, model and Datadog APIs
  casts/                  the asciinema recordings used in the video
docs/                   demo video and screenshots
```

---

## Quick start

### Prerequisites

- An AWS account with Bedrock AgentCore Runtime available in your region
- Docker with buildx (an **arm64** image is mandatory; an x86 image is rejected at runtime creation with an error that does not name the architecture)
- `boto3 >= 1.39.0` locally — earlier versions raise `UnknownServiceError` for the `bedrock-agentcore` client
- An ECS cluster whose services sit behind an ALB

### 1. Build and push an agent

```bash
cd agents/cloudwatch-metrics
export AWS_REGION=us-east-1
export AWS_ACCOUNT_ID=123456789012
export ECR_REPO=ecs-cloudwatch-rca

./build-push.sh          # Linux/macOS
# .\build-push.ps1       # Windows PowerShell
```

The script creates the ECR repository if needed, logs in, sets up a `linux/arm64` buildx builder, and pushes. Verify the result:

```bash
aws ecr describe-images --repository-name "$ECR_REPO" \
  --image-ids imageTag=latest \
  --query 'imageDetails[0].imageManifestMediaType'
```

### 2. Create the execution role

```bash
aws iam create-role --role-name perfpilot-agentcore-role \
  --assume-role-policy-document file://trust-policy.json

aws iam put-role-policy --role-name perfpilot-agentcore-role \
  --policy-name perfpilot-agentcore --policy-document file://iam-policy.json
```

> `ecr:GetAuthorizationToken` **must** be its own statement on `Resource: "*"`. It does not support resource-level scoping, and narrowing it fails silently — the runtime then reports *"Access denied while validating ECR URI"*, which looks like an image problem and is not.

### 3. Create the runtime

```bash
aws bedrock-agentcore-control create-agent-runtime \
  --agent-runtime-name ecs_cloudwatch_rca_runtime \
  --agent-runtime-artifact "containerConfiguration={containerUri=$AWS_ACCOUNT_ID.dkr.ecr.$AWS_REGION.amazonaws.com/$ECR_REPO:latest}" \
  --role-arn arn:aws:iam::$AWS_ACCOUNT_ID:role/perfpilot-agentcore-role \
  --network-configuration '{"networkMode":"PUBLIC"}'
```

Wait for `status: READY`, then follow [`agents/cloudwatch-metrics/DEPLOY.md`](agents/cloudwatch-metrics/DEPLOY.md) for environment variables and the first smoke test. The regression and RCA agents follow the same three steps with their own folders.

### 4. Invoke it

```bash
python agents/cloudwatch-metrics/invoke.py \
  --runtime-arn arn:aws:bedrock-agentcore:us-east-1:123456789012:runtime/ecs_cloudwatch_rca_runtime-XXXXXXXX \
  --region us-east-1 \
  --cluster prod-ecs \
  --filter api,svc \
  --period 60
```

```
Service                          CPU %     Mem %   Requests  Resp (s)     4XX     5XX
-------------------------------------------------------------------------------------
checkout-api                     47.32     61.50    128,400    0.2431      12       3
cart-service                     12.10     33.00      8,400    0.0412       0       0
catalog-api                      22.47     41.20     46,120    0.0738       2       0
```

Add `--start`/`--end` for an arbitrary window, `--json` for the raw payload, `--out report.json` to save it. Swap `--runtime-arn` for `--endpoint http://localhost:8080` to hit a container running locally, before it is pushed.

---

## Invocation payload

```json
{
  "ecs_cluster": "prod-ecs",
  "service_filter": ["api", "svc"],
  "start": "2026-12-09T02:00:00Z",
  "end":   "2026-12-09T04:00:00Z",
  "period_seconds": 60
}
```

| Field | Meaning |
|---|---|
| `ecs_cluster` | Cluster to sweep. Falls back to `DEFAULT_ECS_CLUSTER`. |
| `services` | Explicit list with ARNs — skips discovery entirely. |
| `ecs_service_names` | Explicit names — skips `ListServices`, still resolves load balancers. |
| `service_filter` | Substring list applied to discovered names. |
| `start` / `end` | ISO-8601 window. Defaults to the last 15 minutes. |
| `period_seconds` | CloudWatch period, minimum 60. |

Response:

```json
{
  "passed": true,
  "ecs_cluster": "prod-ecs",
  "service_count": 20,
  "query_count": 180,
  "window": { "start": "...", "end": "..." },
  "services": { "checkout-api": { "summary": {}, "metrics": {}, "running_count": 4 } },
  "warnings": [],
  "errors": []
}
```

---

## Things worth knowing

- **CloudWatch lags real time by 2–3 minutes.** Analysing a window that ends "now" returns empty datapoints. Shift the end back, or wait.
- **`TargetResponseTime`, `4XX` and `5XX` are not published when there is no traffic.** `RequestCount` reports `0`; the latency metrics report nothing at all. That is a quiet service, not a broken collector.
- **ELB dimension values are the ARN suffix**, not the ARN: `targetgroup/my-tg/abc123`, `app/my-alb/def456`.
- **`runtimeSessionId` must be at least 33 characters.** Shorter values are rejected with a validation error.
- **Responses from `invoke_agent_runtime` are streamed.** Join the chunks before parsing JSON.
- **EKS access entries live inside the cluster, not in IAM.** They disappear when the cluster is recreated — re-run `aws eks create-access-entry` plus `associate-access-policy` with `AmazonEKSClusterAdminPolicy`.
- **`DATADOG_SITE` must match your console host** (`us5.datadoghq.com`, not `datadoghq.com`). A mismatch returns `Forbidden`, which reads like an auth failure and is not.

## Try it without an AWS account

```bash
cd demo
export DEMO_DIR=$PWD && source env.sh
python3 -m moto.server -p 5055 -H 127.0.0.1 &
python3 stubs.py & python3 dd_api.py & python3 target_app.py &
python3 seed_aws.py current
(cd ../agents/cloudwatch-metrics && python3 runtime_entry.py &)

python3 ../agents/cloudwatch-metrics/invoke.py --endpoint http://localhost:8080 --cluster prod-ecs
```

The agents are unmodified: they are pointed at local stand-ins through the
environment variables they already support (`AWS_ENDPOINT_URL`,
`GITHUB_API_URL`, `DATADOG_SITE`). Full instructions in [`demo/README.md`](demo/README.md).

## Security

- No credentials are baked into any image. API keys and tokens are passed as **runtime environment variables** only — ECR images are readable by anyone with pull access.
- `.bedrock_agentcore.yaml` and `.agentcore/` are gitignored. They contain local build paths and account identifiers.
- Account IDs, VPC, subnet and security-group IDs in this repository are placeholders.
- The execution role grants read-only CloudWatch, ECS and ELB permissions plus logs and X-Ray. It creates nothing.

## Roadmap

- [ ] Two-window comparison in a single invocation (`baseline_window` + `current_window`)
- [ ] Multi-cluster sweep in one call
- [ ] Cross-account `AssumeRole` so the agents can read an account they are not deployed in
- [ ] Slack and Teams delivery of all three outputs as a single table
- [ ] Metric-only RCA for frozen-code test runs
- [ ] A `k6` metric exporter so the regression agent can read a summary file directly

## License

MIT — see [LICENSE](LICENSE).
