"""
Invoke the RCA agent (AgentCore Runtime) from CircleCI.

Differences from the old Lambda version:
  1. client = boto3.client("bedrock-agentcore")   (was "lambda")
  2. invoke_agent_runtime()                       (was invoke())
  3. the response is streamed, so the chunks must be joined
"""

import json
import os
import uuid

import boto3

RCA_RUNTIME_ARN = os.environ.get("RCA_AGENTCORE_RUNTIME_ARN", "")
QUALIFIER = os.environ.get("AGENTCORE_QUALIFIER", "DEFAULT")
REGION = os.environ.get("AWS_REGION", "us-east-1")

OUT_FILE = "rca_result.json"


def write_failure(msg):
    with open(OUT_FILE, "w") as f:
        json.dump({"passed": False, "error": msg, "rca": {}}, f, indent=2)


def load_cloudwatch_context():
    """Turn the CloudWatch agent output into context for the RCA agent."""
    try:
        with open("cloudwatch_metrics.json") as f:
            return json.load(f).get("summary", {})
    except Exception as exc:
        print(f"CloudWatch context load failed: {exc}")
        return {}


def read_sha(path, fallback=""):
    try:
        with open(path) as f:
            return f.read().strip()
    except Exception:
        return fallback


def main():
    if not RCA_RUNTIME_ARN:
        print("ERROR: RCA_AGENTCORE_RUNTIME_ARN env var is not set")
        write_failure("RCA_AGENTCORE_RUNTIME_ARN missing")
        return

    head_sha = read_sha("/tmp/head_sha.txt", os.environ.get("CIRCLE_SHA1", ""))
    base_sha = read_sha("/tmp/base_sha.txt", head_sha)
    repo = f"{os.environ.get('CIRCLE_PROJECT_USERNAME','')}/{os.environ.get('CIRCLE_PROJECT_REPONAME','')}"

    payload_dict = {
        "repo_full_name": repo,
        "base_sha": base_sha,
        "head_sha": head_sha,
        "files": [],
        "regression_context": {
            "cloudwatch_summary": load_cloudwatch_context(),
        },
    }
    payload = json.dumps(payload_dict).encode("utf-8")

    session_id = f"circleci-rca-{os.environ.get('CIRCLE_BUILD_NUM', '0')}-{uuid.uuid4()}"

    print("Invoking RCA AgentCore Runtime...")
    print("Runtime ARN:", RCA_RUNTIME_ARN)
    print("Repo       :", repo)
    print("Base SHA   :", base_sha)
    print("Head SHA   :", head_sha)

    try:
        client = boto3.client("bedrock-agentcore", region_name=REGION)

        response = client.invoke_agent_runtime(
            agentRuntimeArn=RCA_RUNTIME_ARN,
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

        print("\nRCA Result:")
        print(json.dumps(result, indent=2))

        if result.get("github_error"):
            print("\n=== GITHUB WARNING ===")
            print(" ", result["github_error"])

        rca = result.get("rca", {})
        if rca:
            print("\n=== RCA SUMMARY ===")
            print(" ", rca.get("summary", "N/A"))

            if rca.get("likely_causes"):
                print("\n=== LIKELY CAUSES ===")
                for c in rca["likely_causes"]:
                    print(f"  - {c}")

            if rca.get("recommended_actions"):
                print("\n=== RECOMMENDED ACTIONS ===")
                for a in rca["recommended_actions"]:
                    print(f"  - {a}")

            if rca.get("commits_to_review"):
                print("\n=== COMMITS TO REVIEW ===")
                for c in rca["commits_to_review"]:
                    print(f"  - {c}")

        with open(OUT_FILE, "w") as f:
            json.dump(result, f, indent=2)
        print(f"\nDone! RCA result saved to {OUT_FILE}")

    except Exception as exc:
        print(f"RCA invocation failed: {exc}")
        write_failure(str(exc))


if __name__ == "__main__":
    main()
