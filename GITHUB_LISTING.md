# GitHub listing — copy/paste

Everything here is what you type into GitHub itself, not into the code.

---

## Repository name

```
perfpilot
```

Alternatives if `perfpilot` is taken, or if you prefer something more literal:

| Name | Reads as |
|---|---|
| `perfpilot` | A product. Short, memorable, no explanation needed. **Recommended.** |
| `perfpilot-agentcore` | Same, but signals the AWS stack in the name itself. |
| `ecs-perf-rca` | Pure keywords. Best for search, weakest as a brand. |
| `regression-radar` | Leans on the detection half of the story. |
| `push-to-rootcause` | Leans on the outcome: a commit goes in, a cause comes out. |

---

## Headline (the `#` at the top of the README)

```
PerfPilot
```

with the sub-headline:

```
Autonomous performance regression detection and root-cause analysis for AWS ECS
```

Other sub-headlines that work, depending on what you want to lead with:

- *From git push to root cause, with nobody watching the pipeline*
- *Three AI agents that run your load test, read every metric, and name the commit that broke it*
- *Performance regression detection and RCA as a CI step, on Amazon Bedrock AgentCore*

---

## About (the short description in the right-hand sidebar, 350 char max)

**Recommended — 232 characters:**

```
Three serverless AI agents on Amazon Bedrock AgentCore that run your k6 load test, sweep every ECS service's CloudWatch metrics in one API call, compare them against a stored baseline, and name the commit that caused the regression.
```

This is the one to paste into the **About** box. It carries all four hooks a
reader scans for — the platform (Bedrock AgentCore), the stack (k6, ECS,
CloudWatch), the mechanism (baseline comparison) and the payoff (names the
commit).

**Shorter — 143 characters:**

```
AI-driven performance regression detection and root-cause analysis for AWS ECS, running on Bedrock AgentCore and wired into CircleCI.
```

**Punchiest — 118 characters:**

```
From git push to root cause, automatically. Load test, multi-service metrics, regression verdict and RCA in one CI run.
```

---

## Website field

Point it at the demo so people see it before they read anything:

```
https://github.com/<your-org>/perfpilot#see-it-work
```

---

## Topics (add all of them — GitHub allows 20)

```
aws
amazon-bedrock
bedrock-agentcore
ai-agents
ecs
fargate
cloudwatch
performance-testing
load-testing
k6
regression-detection
root-cause-analysis
observability
devops
circleci
ci-cd
datadog
dynamodb
sre
python
```

---

## Social preview image

Upload `docs/banner.png` under **Settings → General → Social preview**. It is already 1600×900, which is the ratio GitHub crops to.

---

## First release

Tag: `v1.0.0`

Title:

```
v1.0.0 — Multi-service support
```

Body:

```markdown
First public release.

**Agents**
- `cloudwatch-metrics` — discovers every ECS service in a cluster, resolves ALB target groups, and collects CPU, memory, request count, response time and 4XX/5XX for all of them in a single `GetMetricData` call
- `regression` — compares a Datadog window against the DynamoDB baseline for `repo#ref` and returns a per-metric verdict
- `rca` — correlates failing metrics with commits, changed files and deploy times, and returns a ranked root-cause report

**Pipeline**
- CircleCI workflow with four jobs: k6 on EKS, SpeedCurve, CloudWatch collection, then regression detection and RCA

**Infrastructure**
- Terraform module and an idempotent PowerShell script for VPC, ECS cluster, ALB, target group, DynamoDB and IAM

**Notes**
- Images must be `linux/arm64`; an x86 image is rejected at runtime creation
- `boto3 >= 1.39.0` is required for the `bedrock-agentcore` client
```

---

## Before you push

- [ ] Replace `<your-org>` in `README.md` and in the Website field
- [ ] Confirm `.gitignore` is in place before the first `git add` — it excludes `.bedrock_agentcore.yaml` and `.agentcore/`, which carry local build paths and account identifiers
- [ ] Account IDs, VPC, subnet and security-group IDs in this tree are already placeholders; re-check after you edit anything under `infra/`
- [ ] `docs/demo.gif` is 1.9 MB, well under GitHub's 10 MB limit for README images
- [ ] If you want the MP4 to play inline on github.com rather than the GIF, open a draft issue, drag `docs/demo.mp4` into the comment box, copy the `https://github.com/user-attachments/...` URL it generates, and use that in a `<video>` tag — GitHub will not play an MP4 served from the repo itself
