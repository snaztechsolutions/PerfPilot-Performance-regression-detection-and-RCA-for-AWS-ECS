# Demo sandbox

This is what the video in the README was recorded against. It runs the three
agents' real code on one machine, with no AWS account and no SaaS keys.

**Real:** the agent source, the AgentCore HTTP contract, every boto3 call, the
k6 load test, the git history the RCA agent correlates, the comparison engine
and the thresholds.

**Local stand-ins:** the AWS APIs (a [moto](https://github.com/getmoto/moto)
server), the Datadog query API, the GitHub compare API — which answers from a
real local git repository — and the Bedrock model endpoint. The agents are not
modified for any of it; they are pointed at the stand-ins with the environment
variables they already support (`AWS_ENDPOINT_URL`, `GITHUB_API_URL`,
`DATADOG_SITE`).

---

## What you need

```bash
pip install bedrock-agentcore "boto3>=1.39.0" "moto[server]" flask pyyaml
curl -sL https://github.com/grafana/k6/releases/download/v0.55.0/k6-v0.55.0-linux-amd64.tar.gz \
  | tar xz --strip-components=1 -C . k6-v0.55.0-linux-amd64/k6
```

The Datadog stand-in serves TLS on `api.dd.local`, so it needs a certificate
the agent's HTTP client will trust:

```bash
mkdir -p certs && openssl req -x509 -newkey rsa:2048 -nodes -days 365 \
  -keyout certs/dd.key -out certs/dd.crt -subj "/CN=api.dd.local" \
  -addext "subjectAltName=DNS:api.dd.local"
sudo cp certs/dd.crt /usr/local/share/ca-certificates/dd-local.crt
sudo update-ca-certificates
echo "127.0.0.1 api.dd.local" | sudo tee -a /etc/hosts
```

## Bring it up

```bash
export DEMO_DIR=$PWD
source env.sh

python3 -m moto.server -p 5055 -H 127.0.0.1 &      # AWS APIs
python3 stubs.py &                                 # GitHub compare + model endpoint
python3 dd_api.py &                                # Datadog query API (needs root for :443)
python3 target_app.py &                            # the service under test

python3 seed_aws.py current                        # VPC, ALB, 20 ECS services, metrics
(cd ../agents/cloudwatch-metrics && python3 runtime_entry.py &)
```

## Run the pipeline

```bash
./k6 run --vus 10 --duration 20s --summary-export=current-summary.json load.js
python3 k6_to_dd.py current-summary.json dd_live.json

python3 ../agents/cloudwatch-metrics/invoke.py \
    --endpoint http://localhost:8080 --cluster prod-ecs --period 60

python3 detect_regression.py          # seeds on the first run, compares after
python3 run_rca.py
```

To produce a regression, run k6 once against a healthy `target_app.py`, keep
that summary as the baseline, then restart it slow and run again:

```bash
SLOW_MS=34 ERROR_RATE=0.022 python3 target_app.py &
```

## Re-recording the video

`s1_push.sh` … `s5_rca.sh` are the five scenes. Each types its commands at a
human speed and runs them for real.

```bash
asciinema rec --cols 112 --rows 30 -c "bash s2_k6.sh" casts/s2_k6.cast
agg --font-family "DejaVu Sans Mono" --font-size 21 --line-height 1.3 \
    casts/s2_k6.cast casts/s2_k6.gif
```

The `.cast` files from the recording in the README are kept in `casts/` — they
are plain JSON, so you can replay them with
`asciinema play casts/s3_cw.cast` without starting anything.
