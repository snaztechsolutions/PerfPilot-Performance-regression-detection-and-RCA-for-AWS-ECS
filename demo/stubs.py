"""Local stand-ins for the two services the demo cannot reach offline.

  * a GitHub-compatible /compare endpoint, answered from a real local git repo
  * a Bedrock-compatible /model/<id>/invoke endpoint

The agent code is unmodified: it is pointed at these with GITHUB_API_URL and
AWS_ENDPOINT_URL, so the HTTP round trip, the payload shapes and the parsing
are all real.
"""
import json
import os
import subprocess

from flask import Flask, jsonify, request

import os as _os
_HERE = _os.path.dirname(_os.path.abspath(__file__))


def _here(*parts):
    return _os.path.join(_HERE, *parts)

app = Flask(__name__)
REPO = os.environ.get("DEMO_GIT_REPO", _here("checkout-api"))


def git(*args):
    return subprocess.run(["git", "-C", REPO, *args],
                          capture_output=True, text=True).stdout.strip()


@app.get("/repos/<owner>/<repo>/compare/<path:rng>")
def compare(owner, repo, rng):
    base, head = rng.split("...") if "..." in rng else rng.split("..")
    log = git("log", "--format=%H%x1f%an%x1f%s", f"{base}..{head}")
    commits = []
    for line in log.splitlines():
        sha, author, subject = line.split("\x1f")
        commits.append({"sha": sha, "commit": {"message": subject,
                                               "author": {"name": author}}})
    names = git("diff", "--name-only", base, head).splitlines()
    stats = git("diff", "--numstat", base, head).splitlines()
    files = []
    for row in stats:
        add, rem, path = row.split("\t")
        files.append({"filename": path, "additions": int(add),
                      "deletions": int(rem), "changes": int(add) + int(rem)})
    return jsonify({
        "status": "ahead",
        "ahead_by": len(commits),
        "behind_by": 0,
        "total_commits": len(commits),
        "commits": list(reversed(commits)),
        "files": files or [{"filename": n} for n in names],
    })


@app.post("/model/<path:model_id>/invoke")
def invoke_model(model_id):
    """Answer in the Nova response shape the agent parses."""
    body = request.get_json(force=True, silent=True) or {}
    prompt = json.dumps(body)[:4000]

    import re
    found = re.findall(r'sha\\?":\s*\\?"([0-9a-f]{7,40})', prompt)
    suspect = found[-1][:7] if found else "unknown"

    analysis = {
        "summary": (
            "Response time on checkout-api roughly doubled inside the test window "
            "while every other service in the cluster stayed flat, and the change "
            "lines up with the cache TTL edit in this range. The narrow blast radius "
            "and the matching 5XX onset both point at the cache layer rather than at "
            "infrastructure or load."
        ),
        "likely_causes": [
            "Cache TTL reduced from 3600s to 30s in src/cache/redis_client.ts, "
            "collapsing the hit ratio and pushing reads to the origin",
            "Origin saturation on checkout-api showing up as elevated CPU and 5XX",
            "No change observed on the other 19 services, which rules out a shared "
            "dependency or a cluster-wide event",
        ],
        "recommended_actions": [
            "Restore the TTL in src/cache/redis_client.ts and re-run the load test",
            "Add a cache hit-ratio threshold to the regression config so this fails earlier",
            "Check connection-pool sizing on checkout-api before raising desired count",
        ],
        "commits_to_review": [suspect, "cache ttl"],
    }

    return jsonify({
        "output": {"message": {"content": [{"text": json.dumps(analysis)}]}},
        "stopReason": "end_turn",
        "usage": {"inputTokens": 741, "outputTokens": 268},
    })


if __name__ == "__main__":
    app.run(host="127.0.0.1", port=8099, threaded=True)
