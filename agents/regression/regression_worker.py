# ==========================================================
# Regression agent - Datadog metrics compared against the DynamoDB baseline
#
# AgentCore Runtime entrypoint: runtime_entry.py -> invoke()
# The Lambda handler still works too: regression_worker.lambda_handler
#
# Kaam:
#   1. Fetch the current metrics from Datadog (speedcurve + k6)
#   2. Read the baseline from DynamoDB
#   3. First run for a ref -> seed the baseline
#   4. Otherwise compare -> regression bool + severity + reasons
# ==========================================================

import json
import logging
import os

import urllib3

# ---------------------------------------------------------------------------
# The sys.path bootstrap was removed: inside the container everything is under /app.
# The OTEL import is wrapped in try/except so a failure cannot crash the container.
# ---------------------------------------------------------------------------
from agents_common.baseline_dynamo import (
    baseline_key,
    delete_baseline,
    get_baseline,
    put_baseline,
)
from agents_common.datadog_query import latest_window, query_scalar_avg
from agents_common.regression_compare import evaluate_regression
from agents_common.thresholds import load_threshold_config

try:
    from agents_common.otel_setup import init_otel
except Exception:  # pragma: no cover
    def init_otel(_name=None):
        return None

logger = logging.getLogger()
logger.setLevel(logging.INFO)

http = urllib3.PoolManager()
_tracer = init_otel(os.environ.get("OTEL_SERVICE_NAME", "regression-worker"))

AWS_REGION = os.environ.get("AWS_REGION", "us-east-1")


def _speedcurve_metrics():
    p = os.environ.get("SPEEDCURVE_METRIC_PREFIX", "speedcurve")
    return [f"{p}.lcp", f"{p}.cls", f"{p}.tti"]


def _k6_metrics():
    raw = os.environ.get("K6_METRIC_NAMES", "")
    if not raw.strip():
        return []
    return [m.strip() for m in raw.split(",") if m.strip()]


def _tag_suffix():
    return "{*}"


def _fetch_current_metrics():
    site = os.environ.get("DATADOG_SITE", "datadoghq.com")
    api = os.environ.get("DATADOG_API_KEY")
    app = os.environ.get("DATADOG_APP_KEY")
    if not api or not app:
        raise ValueError("DATADOG_API_KEY and DATADOG_APP_KEY are required")

    from_ts, to_ts = latest_window()
    tag = _tag_suffix()
    out = {}
    errors = []

    for m in _speedcurve_metrics() + _k6_metrics():
        q = f"avg:{m}{tag}"
        val, err = query_scalar_avg(http, site, api, app, q, from_ts, to_ts)
        if val is not None:
            out[m] = val
        else:
            errors.append(f"{m}:{err}")

    return out, errors, from_ts, to_ts


def _invoke_rca_agent(payload):
    """
    The RCA agent now runs on AgentCore Runtime rather than Lambda.

    NOTE: normally CircleCI calls the RCA agent itself (ci/run_rca.py), so
    this function only runs when RCA_AGENTCORE_RUNTIME_ARN is set AND
    skip_rca is false.
    """
    import uuid

    import boto3

    arn = os.environ.get("RCA_AGENTCORE_RUNTIME_ARN", "")
    if not arn:
        return {"skipped": True, "reason": "RCA_AGENTCORE_RUNTIME_ARN not set"}

    client = boto3.client("bedrock-agentcore", region_name=AWS_REGION)
    resp = client.invoke_agent_runtime(
        agentRuntimeArn=arn,
        runtimeSessionId=f"regression-rca-{uuid.uuid4()}",
        qualifier=os.environ.get("AGENTCORE_QUALIFIER", "DEFAULT"),
        contentType="application/json",
        accept="application/json",
        payload=json.dumps(payload).encode("utf-8"),
    )

    chunks = []
    for chunk in resp.get("response", []):
        chunks.append(chunk.decode("utf-8") if isinstance(chunk, bytes) else str(chunk))
    return json.loads("".join(chunks).strip())


def _resolve_event(event):
    """Supports a direct invoke, an AgentCore payload and the nested formats."""
    if not isinstance(event, dict):
        return {}
    payload = event.get("payload") or event.get("data") or event.get("input") or event
    if not isinstance(payload, dict):
        payload = event
    return payload


def lambda_handler(event, context=None):
    print("Incoming Event:", json.dumps(event, default=str))
    evt = _resolve_event(event)

    repo = evt.get("repo_full_name") or os.environ.get("DEFAULT_REPO_FULL_NAME", "unknown/unknown")
    ref = evt.get("ref") or os.environ.get("DEFAULT_REF", "main")
    head = evt.get("head_sha") or ""
    action = (evt.get("action") or "").lower()

    repo_k = baseline_key(repo, ref)

    # ----------------------------------------------------------
    # PROMOTE BASELINE ACTION
    # ----------------------------------------------------------
    if action == "promote_baseline":
        delete_baseline(repo_k)
        return {
            "passed": True,
            "regression": False,
            "message": "baseline_cleared_next_run_will_seed",
            "repo_key": repo_k,
        }

    config = load_threshold_config()

    # ----------------------------------------------------------
    # FETCH DATADOG METRICS
    # ----------------------------------------------------------
    try:
        current, dd_errors, from_ts, to_ts = _fetch_current_metrics()
    except Exception as e:
        logger.exception("Datadog fetch failed")
        return {"passed": False, "error": str(e), "regression": False}

    # ----------------------------------------------------------
    # FORCE REGRESSION OVERRIDE (for testing)
    # ----------------------------------------------------------
    if evt.get("force_regression"):
        fake = evt.get("fake_metrics", {})
        if fake:
            current.update(fake)
            logger.info("FORCE_REGRESSION active - overriding metrics with fake values")

    if not current:
        return {
            "passed": False,
            "regression": False,
            "error": "no_metrics_from_datadog",
            "datadog_errors": dd_errors,
        }

    # ----------------------------------------------------------
    # BASELINE FROM DYNAMODB
    # ----------------------------------------------------------
    try:
        row = get_baseline(repo_k)
    except ValueError as e:
        return {"passed": False, "regression": False, "error": str(e)}

    # First run for this ref: seed the baseline instead of failing
    if not row:
        put_baseline(repo_k, current, head, {"window": [from_ts, to_ts]})
        return {
            "passed": True,
            "regression": False,
            "baseline_seeded": True,
            "repo_key": repo_k,
            "metrics": current,
            "datadog_warnings": dd_errors,
        }

    # ----------------------------------------------------------
    # COMPARE
    # ----------------------------------------------------------
    baseline_metrics = row.get("baseline_metrics") or {}
    if isinstance(baseline_metrics, str):
        baseline_metrics = json.loads(baseline_metrics)

    if _tracer:
        with _tracer.start_as_current_span("regression.evaluate"):
            eval_result = evaluate_regression(baseline_metrics, current, config)
    else:
        eval_result = evaluate_regression(baseline_metrics, current, config)

    out = {
        "passed": not eval_result["regression"],
        "agent": "regression-worker",
        "regression": eval_result["regression"],
        "severity": eval_result.get("severity"),
        "reasons": eval_result.get("reasons", []),
        "metrics_delta": eval_result.get("metrics_delta", {}),
        "current_metrics": current,
        "baseline_metrics": baseline_metrics,
        "baseline_run_id": row.get("head_sha", ""),
        "current_run_id": head,
        "repo_key": repo_k,
        "datadog_warnings": dd_errors,
        "query_window": {"from": from_ts, "to": to_ts},
        # Pass the CloudWatch context back so it reaches the RCA agent
        "cloudwatch_context": evt.get("cloudwatch_context", {}),
    }

    # ----------------------------------------------------------
    # RCA runs only when a regression is found AND skip_rca is false
    #
    # The "skip_rca" flag is now respected. It used to be ignored, so the
    # RCA agent ran twice: once from here and once from CircleCI.
    # ----------------------------------------------------------
    skip_rca = bool(evt.get("skip_rca", True))  # default: skip
    if eval_result["regression"] and not skip_rca:
        try:
            rca_payload = {
                "repo_full_name": repo,
                "base_sha": row.get("head_sha", ""),
                "head_sha": head,
                "files": [],
                "regression_context": {
                    "regression": eval_result["regression"],
                    "metrics_delta": eval_result.get("metrics_delta", {}),
                    "severity": eval_result.get("severity"),
                    "reasons": eval_result.get("reasons", []),
                    "cloudwatch_context": evt.get("cloudwatch_context", {}),
                },
            }
            out["rca"] = _invoke_rca_agent(rca_payload)
            print("RCA completed")
        except Exception as e:
            logger.exception("RCA invocation failed")
            out["rca_error"] = str(e)
    elif eval_result["regression"]:
        out["rca_note"] = "skip_rca=true - the RCA agent runs as a separate CircleCI step"

    print("Response:", json.dumps(out, default=str))
    return out


if __name__ == "__main__":
    import argparse

    parser = argparse.ArgumentParser(description="Test regression agent locally")
    parser.add_argument("--repo", default=os.environ.get("DEFAULT_REPO_FULL_NAME", ""))
    parser.add_argument("--ref", default="main")
    parser.add_argument("--head", default="")
    parser.add_argument("--promote", action="store_true", help="clear the stored baseline")
    args = parser.parse_args()

    evt = {"repo_full_name": args.repo, "ref": args.ref, "head_sha": args.head}
    if args.promote:
        evt["action"] = "promote_baseline"

    print(json.dumps(lambda_handler(evt, None), indent=2, default=str))
