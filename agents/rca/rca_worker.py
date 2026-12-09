# ==========================================================
# RCA agent - GitHub compare + Bedrock narrative
#
# AgentCore Runtime entrypoint: runtime_entry.py -> invoke()
# The Lambda handler still works too: rca_worker.lambda_handler
# ==========================================================

import json
import logging
import os

import urllib3

# ---------------------------------------------------------------------------
# The sys.path bootstrap was removed: inside the container everything is under /app.
# The OTEL import is wrapped in try/except so a failure cannot crash the container.
# ---------------------------------------------------------------------------
try:
    from agents_common.otel_setup import init_otel
except Exception:  # pragma: no cover
    def init_otel(_name=None):
        return None

logger = logging.getLogger()
logger.setLevel(logging.INFO)

http = urllib3.PoolManager()
_tracer = init_otel(os.environ.get("OTEL_SERVICE_NAME", "rca-worker"))

AWS_REGION = os.environ.get("AWS_REGION", "us-east-1")


def _github_compare(owner, repo, base_sha, head_sha, token):
    api = os.environ.get("GITHUB_API_URL", "https://api.github.com").rstrip("/")
    url = f"{api}/repos/{owner}/{repo}/compare/{base_sha}...{head_sha}"
    headers = {
        "Accept": "application/vnd.github+json",
        "X-GitHub-Api-Version": "2022-11-28",
        "User-Agent": "rca-worker",
    }
    if token:
        headers["Authorization"] = f"token {token}"

    try:
        resp = http.request("GET", url, headers=headers, timeout=30.0)
    except Exception as exc:
        logger.exception("GitHub request failed")
        return None, 0, str(exc)

    if resp.status != 200:
        return None, resp.status, resp.data.decode("utf-8", errors="replace")
    return json.loads(resp.data.decode("utf-8")), resp.status, None


def _bedrock_rca(files, regression_context, compare_json):
    import boto3

    # Region is set explicitly, otherwise the container raises NoRegionError.
    client = boto3.client("bedrock-runtime", region_name=AWS_REGION)

    commits = compare_json.get("commits", []) if compare_json else []
    commit_summaries = []
    for c in commits[:30]:
        commit_summaries.append(
            {
                "sha": (c.get("sha") or "")[:8],
                "message": (c.get("commit") or {}).get("message", "")[:500],
                "author": ((c.get("commit") or {}).get("author") or {}).get("name"),
            }
        )

    prompt = f"""You are an RCA engineer. Given metric regression signals, changed files, and recent commits, explain likely root cause and concrete next steps.

Changed files: {json.dumps(files)}
Regression analysis: {json.dumps(regression_context)}
Commit summaries: {json.dumps(commit_summaries)}
Total commits in range: {compare_json.get("total_commits") if compare_json else 0}

Respond with JSON only:
{{
  "summary": "one paragraph",
  "likely_causes": ["..."],
  "recommended_actions": ["..."],
  "commits_to_review": ["sha or message fragments"]
}}
"""

    try:
        resp = client.invoke_model(
            modelId=os.environ.get("RCA_MODEL_ID", "amazon.nova-micro-v1:0"),
            body=json.dumps(
                {
                    "messages": [{"role": "user", "content": [{"text": prompt}]}],
                    "inferenceConfig": {"maxTokens": 800, "temperature": 0.3},
                }
            ),
        )
        body = json.loads(resp["body"].read())
        text = body["output"]["message"]["content"][0]["text"]
    except Exception as exc:
        logger.exception("Bedrock invoke failed")
        return {
            "summary": f"RCA generation failed: {exc}",
            "likely_causes": [],
            "recommended_actions": [],
            "commits_to_review": [],
        }

    try:
        start = text.index("{")
        end = text.rindex("}") + 1
        return json.loads(text[start:end])
    except (ValueError, json.JSONDecodeError):
        return {
            "summary": text,
            "likely_causes": [],
            "recommended_actions": [],
            "commits_to_review": [],
        }


def _resolve_event(event):
    """
    Normalize the event.

    Supports a direct Lambda invoke, an AgentCore payload, and the nested
    {"payload": {...}} / {"input": {...}} shapes.
    """
    if not isinstance(event, dict):
        return {}
    payload = event.get("payload") or event.get("data") or event.get("input") or event
    if not isinstance(payload, dict):
        payload = event
    return payload


def lambda_handler(event, context=None):
    print("Incoming Event:", json.dumps(event, default=str))
    evt = _resolve_event(event)

    token = os.environ.get("GITHUB_TOKEN", "")
    repo_full = evt.get("repo_full_name") or os.environ.get("DEFAULT_REPO_FULL_NAME", "")
    base_sha = evt.get("base_sha") or ""
    head_sha = evt.get("head_sha") or ""
    files = evt.get("files") or []
    regression_context = evt.get("regression_context") or {}

    if not repo_full or "/" not in repo_full:
        return {"passed": False, "error": "repo_full_name required"}

    owner, repo = repo_full.split("/", 1)

    if not base_sha or not head_sha:
        return {
            "passed": False,
            "error": "base_sha and head_sha required for compare",
            "rca": {"summary": "Insufficient git range; provide webhook before/after SHAs."},
        }

    compare = None
    gh_err = None

    if _tracer:
        with _tracer.start_as_current_span("rca.github_compare"):
            compare, status, err_body = _github_compare(owner, repo, base_sha, head_sha, token)
    else:
        compare, status, err_body = _github_compare(owner, repo, base_sha, head_sha, token)

    if compare is None:
        gh_err = f"github_{status}:{(err_body or '')[:500]}"
        logger.warning("GitHub compare failed: %s", gh_err)

    rca = _bedrock_rca(files, regression_context, compare or {})

    out = {
        "passed": True,
        "agent": "rca-worker",
        "github_error": gh_err,
        "compare": {
            "ahead_by": compare.get("ahead_by") if compare else None,
            "behind_by": compare.get("behind_by") if compare else None,
            "status": compare.get("status") if compare else None,
            "files_changed": compare.get("files") if compare else None,
        },
        "rca": rca,
    }
    print("Response:", json.dumps(out, default=str))
    return out


if __name__ == "__main__":
    import argparse

    parser = argparse.ArgumentParser(description="Test RCA agent locally")
    parser.add_argument("--repo", default=os.environ.get("DEFAULT_REPO_FULL_NAME", ""))
    parser.add_argument("--base", default="")
    parser.add_argument("--head", default="")
    args = parser.parse_args()

    evt = {
        "repo_full_name": args.repo,
        "base_sha": args.base,
        "head_sha": args.head,
    }
    print(json.dumps(lambda_handler(evt, None), indent=2, default=str))
