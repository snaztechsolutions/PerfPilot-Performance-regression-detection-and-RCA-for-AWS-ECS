"""
Invoke the regression agent (AgentCore Runtime) from CircleCI.

Differences from the old Lambda version:
  1. client = boto3.client("bedrock-agentcore")   (was "lambda")
  2. invoke_agent_runtime()                       (was invoke())
  3. the response is streamed, so the chunks must be joined

NOTE: the regression agent reads its metrics from DATADOG, not CloudWatch.
      cloudwatch_context is only passed through for the RCA agent.
"""

import json
import os
import uuid

import boto3

RUNTIME_ARN = os.environ.get("REGRESSION_AGENTCORE_RUNTIME_ARN", "")
QUALIFIER = os.environ.get("AGENTCORE_QUALIFIER", "DEFAULT")
REGION = os.environ.get("AWS_REGION", "us-east-1")

OUT_FILE = "regression_result.json"


def write_failure(msg):
    with open(OUT_FILE, "w") as f:
        json.dump({"passed": False, "regression": False, "error": msg}, f, indent=2)


def load_cloudwatch_context():
    try:
        with open("cloudwatch_metrics.json") as f:
            ctx = json.load(f).get("summary", {})
            print("CloudWatch context:", json.dumps(ctx, indent=2))
            return ctx
    except Exception as exc:
        print(f"CW load failed: {exc}")
        return {}


def read_sha(path, fallback=""):
    try:
        with open(path) as f:
            return f.read().strip()
    except Exception:
        return fallback


def main():
    if not RUNTIME_ARN:
        print("ERROR: REGRESSION_AGENTCORE_RUNTIME_ARN env var is not set")
        write_failure("REGRESSION_AGENTCORE_RUNTIME_ARN missing")
        return

    head_sha = read_sha("/tmp/head_sha.txt", os.environ.get("CIRCLE_SHA1", ""))
    repo = f"{os.environ.get('CIRCLE_PROJECT_USERNAME','')}/{os.environ.get('CIRCLE_PROJECT_REPONAME','')}"

    payload_dict = {
        "repo_full_name": repo,
        "ref": os.environ.get("CIRCLE_BRANCH", "main"),
        "head_sha": head_sha,
        "cloudwatch_context": load_cloudwatch_context(),
        # RCA runs in its own job step (ci/run_rca.py), so it is skipped here
        "skip_rca": True,
    }

    # To reset the baseline, set PROMOTE_BASELINE=true
    if os.environ.get("PROMOTE_BASELINE", "").lower() == "true":
        payload_dict["action"] = "promote_baseline"
        print("PROMOTE_BASELINE=true - clearing the stored baseline")

    payload = json.dumps(payload_dict).encode("utf-8")
    session_id = f"circleci-reg-{os.environ.get('CIRCLE_BUILD_NUM', '0')}-{uuid.uuid4()}"

    print("Invoking Regression AgentCore Runtime...")
    print("Runtime ARN:", RUNTIME_ARN)
    print("Repo       :", repo)
    print("Head SHA   :", head_sha)

    try:
        client = boto3.client("bedrock-agentcore", region_name=REGION)

        response = client.invoke_agent_runtime(
            agentRuntimeArn=RUNTIME_ARN,
            runtimeSessionId=session_id,
            qualifier=QUALIFIER,
            contentType="application/json",
            accept="application/json",
            payload=payload,
        )

        chunks = []
        for chunk in response.get("response", []):
            chunks.append(chunk.decode("utf-8") if isinstance(chunk, bytes) else str(chunk))
        raw = "".join(chunks).strip()

        result = json.loads(raw)
        if isinstance(result, dict) and "body" in result and "statusCode" in result:
            try:
                result = json.loads(result["body"])
            except Exception:
                pass

        print("\nRegression Result:")
        print(json.dumps(result, indent=2))

        if result.get("baseline_seeded"):
            print("\n=== BASELINE SEEDED ===")
            print("  First run for this ref - baseline saved.")
            print("  Comparison starts from the next run.")

        if result.get("datadog_warnings"):
            print("\n=== DATADOG WARNINGS ===")
            for w in result["datadog_warnings"]:
                print(f"  {w}")

        if result.get("regression"):
            print("\n=== REGRESSION DETECTED ===")
            print("  Severity:", result.get("severity"))
            for r in result.get("reasons", []):
                print(f"  - {r}")
        elif not result.get("baseline_seeded"):
            print("\nNo regression detected.")

        if result.get("metrics_delta"):
            print("\n=== METRICS DELTA ===")
            for name, d in result["metrics_delta"].items():
                print(f"  {name}: {d.get('baseline'):.4g} -> {d.get('current'):.4g} "
                      f"({d.get('delta_pct'):+.1f}%)")

        with open(OUT_FILE, "w") as f:
            json.dump(result, f, indent=2)
        print(f"\nDone! Regression result saved to {OUT_FILE}")

    except Exception as exc:
        print(f"Regression invocation failed: {exc}")
        write_failure(str(exc))


if __name__ == "__main__":
    main()
