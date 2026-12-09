#!/usr/bin/env python3
"""
Invoke the ECS CloudWatch agent and print the result as a table.

Examples
--------
    # Every service in the cluster, last 15 minutes
    python invoke.py --runtime-arn arn:aws:bedrock-agentcore:... --cluster prod

    # Named services only
    python invoke.py --runtime-arn ... --cluster prod --services svc-a,svc-b

    # Services matching a substring
    python invoke.py --runtime-arn ... --cluster prod --filter checkout

    # A specific test window
    python invoke.py --runtime-arn ... --cluster prod \\
        --start 2026-01-15T20:00:00Z --end 2026-01-15T21:00:00Z

    # Save the full JSON alongside the table
    python invoke.py --runtime-arn ... --cluster prod --out metrics.json

    # Against a container running locally, before it is deployed
    python invoke.py --endpoint http://localhost:8080 --cluster prod
"""

import argparse
import json
import sys
import urllib.request
import uuid

import boto3


def invoke_endpoint(endpoint, payload):
    """Call the container's /invocations directly.

    The AgentCore Runtime contract is a plain HTTP POST, so the same payload
    works against a local container and against a deployed runtime. Useful for
    testing an image before it is pushed.
    """
    req = urllib.request.Request(
        endpoint.rstrip("/") + "/invocations",
        data=json.dumps(payload).encode("utf-8"),
        headers={"Content-Type": "application/json"},
        method="POST",
    )
    with urllib.request.urlopen(req, timeout=120) as resp:
        return json.loads(resp.read().decode("utf-8"))


def invoke(runtime_arn, region, payload):
    client = boto3.client("bedrock-agentcore", region_name=region)
    resp = client.invoke_agent_runtime(
        agentRuntimeArn=runtime_arn,
        runtimeSessionId=f"cli-{uuid.uuid4()}",
        qualifier="DEFAULT",
        contentType="application/json",
        accept="application/json",
        payload=json.dumps(payload).encode("utf-8"),
    )
    chunks = [
        c.decode("utf-8") if isinstance(c, bytes) else str(c)
        for c in resp.get("response", [])
    ]
    return json.loads("".join(chunks).strip())


def fmt(value, width=10, integer=False):
    """
    Right-align a number, or show a dash when there is no data.

    Counts (requests, error codes) are whole numbers and are shown without
    decimals. Rates and durations keep their precision.
    """
    if value is None:
        return "-".rjust(width)
    if not isinstance(value, (int, float)):
        return str(value).rjust(width)

    if integer:
        return f"{value:,.0f}".rjust(width)
    if value >= 1000:
        return f"{value:,.0f}".rjust(width)
    if value >= 1:
        return f"{value:.2f}".rjust(width)
    return f"{value:.4f}".rjust(width)


def print_table(result):
    services = result.get("services", {})
    if not services:
        print("No services returned.")
        return

    window = result.get("window", {})
    print()
    print(f"Cluster : {result.get('ecs_cluster')}")
    print(f"Window  : {window.get('start')}  ->  {window.get('end')}")
    print(f"Services: {result.get('service_count')}   Queries: {result.get('query_count')}")
    print()

    cols = [
        ("Service", 28),
        ("CPU %", 10),
        ("Mem %", 10),
        ("Requests", 11),
        ("Resp (s)", 10),
        ("4XX", 8),
        ("5XX", 8),
    ]

    header = "".join(name.ljust(w) if i == 0 else name.rjust(w)
                     for i, (name, w) in enumerate(cols))
    print(header)
    print("-" * len(header))

    for name in sorted(services):
        summary = services[name].get("summary", {})
        row = name[:27].ljust(28)
        row += fmt(summary.get("CPUUtilization"))
        row += fmt(summary.get("MemoryUtilization"))
        row += fmt(summary.get("RequestCount"), 11, integer=True)
        row += fmt(summary.get("TargetResponseTime"))
        row += fmt(summary.get("HTTPCode_Target_4XX_Count"), 8, integer=True)
        row += fmt(summary.get("HTTPCode_Target_5XX_Count"), 8, integer=True)
        print(row)

    print()

    warnings = result.get("warnings") or []
    if warnings:
        print("Warnings:")
        for w in warnings:
            print(f"  - {w}")
        print()


def main():
    p = argparse.ArgumentParser(description=__doc__,
                                formatter_class=argparse.RawDescriptionHelpFormatter)
    p.add_argument("--runtime-arn", default="",
                   help="Deployed AgentCore runtime ARN")
    p.add_argument("--endpoint", default="",
                   help="Call a locally running container instead, e.g. http://localhost:8080")
    p.add_argument("--region", default="us-east-1")
    p.add_argument("--cluster", required=True)
    p.add_argument("--services", default="", help="Comma-separated names; omit to discover all")
    p.add_argument("--filter", default="", help="Substring filter on service names")
    p.add_argument("--start", default="", help="ISO-8601, e.g. 2026-01-15T20:00:00Z")
    p.add_argument("--end", default="", help="ISO-8601")
    p.add_argument("--period", type=int, default=60)
    p.add_argument("--out", default="", help="Write the full JSON response to this file")
    p.add_argument("--json", action="store_true", help="Print raw JSON instead of a table")
    args = p.parse_args()

    if not args.runtime_arn and not args.endpoint:
        p.error("one of --runtime-arn or --endpoint is required")

    payload = {"ecs_cluster_name": args.cluster, "period": args.period}
    if args.services:
        payload["ecs_service_names"] = [s.strip() for s in args.services.split(",") if s.strip()]
    if args.filter:
        payload["service_filter"] = args.filter
    if args.start:
        payload["start_time"] = args.start
    if args.end:
        payload["end_time"] = args.end

    print("Invoking agent...", file=sys.stderr)
    print(f"Payload: {json.dumps(payload)}", file=sys.stderr)

    try:
        if args.endpoint:
            result = invoke_endpoint(args.endpoint, payload)
        else:
            result = invoke(args.runtime_arn, args.region, payload)
    except Exception as exc:
        print(f"Invocation failed: {exc}", file=sys.stderr)
        sys.exit(1)

    if not result.get("passed"):
        print(f"Agent returned an error: {result.get('error')}", file=sys.stderr)
        if result.get("warnings"):
            for w in result["warnings"]:
                print(f"  - {w}", file=sys.stderr)
        sys.exit(1)

    if args.json:
        print(json.dumps(result, indent=2))
    else:
        print_table(result)

    if args.out:
        with open(args.out, "w") as f:
            json.dump(result, f, indent=2)
        print(f"Full response written to {args.out}", file=sys.stderr)


if __name__ == "__main__":
    main()
