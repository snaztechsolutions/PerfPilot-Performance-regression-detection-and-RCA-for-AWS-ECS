DEMO_DIR="${DEMO_DIR:-$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)}"
export AWS_ENDPOINT_URL=http://127.0.0.1:5055
export AWS_ENDPOINT_URL_BEDROCK_RUNTIME=http://127.0.0.1:8099
export AWS_ACCESS_KEY_ID=test AWS_SECRET_ACCESS_KEY=test
export AWS_REGION=us-east-1 AWS_DEFAULT_REGION=us-east-1
export GITHUB_API_URL=http://127.0.0.1:8099 GITHUB_TOKEN=local-demo
export DATADOG_SITE=dd.local DATADOG_API_KEY=local-demo-key DATADOG_APP_KEY=local-demo-app
export BASELINE_TABLE_NAME=regression-baseline
export SPEEDCURVE_METRIC_PREFIX=speedcurve
export K6_METRIC_NAMES=k6.http_req_duration.p95,k6.http_req_duration.avg,k6.checkout_duration.p95,k6.error_rate.pct,k6.http_reqs.rate
export REGRESSION_THRESHOLDS_PATH="$DEMO_DIR/../agents/regression/config/regression_thresholds.yaml"
export PYTHONWARNINGS=ignore
