# ==========================================================
# ECS CloudWatch Agent (multi-service)
#
# Collects ECS service and Application Load Balancer metrics from
# CloudWatch for one or many services in a cluster.
#
# Entrypoint for AgentCore Runtime : runtime_entry.py -> invoke()
# Entrypoint for AWS Lambda        : ecs_cloudwatch_rca.lambda_handler
#
# Metrics per service (6):
#   1. CPUUtilization              (AWS/ECS)
#   2. MemoryUtilization           (AWS/ECS)
#   3. RequestCount                (AWS/ApplicationELB, target group)
#   4. TargetResponseTime          (AWS/ApplicationELB, target group)
#   5. HTTPCode_Target_5XX_Count   (AWS/ApplicationELB, target group)
#   6. HTTPCode_Target_4XX_Count   (AWS/ApplicationELB, target group)
#
# Service selection, in order of precedence:
#   1. "services"          explicit list with per-service ARNs
#   2. "ecs_service_names" list of names, ARNs resolved automatically
#   3. "ecs_service_name"  single name (backward compatible)
#   4. discovery           every service in the cluster
#
# All metrics are fetched through the CloudWatch GetMetricData batch API,
# which accepts up to 500 queries per call. Twenty services at six metrics
# each is 120 queries, so a typical run makes one API call rather than one
# per metric.
# ==========================================================

import json
import logging
import os
import re
from datetime import datetime, timedelta, timezone
from typing import Any, Dict, List, Optional, Tuple

import boto3

# Tracing is optional. If the module or its dependencies are missing,
# fall back to a no-op so the container still starts.
try:
    from agents_common.otel_setup import init_otel
except Exception:  # pragma: no cover
    def init_otel(_name=None):
        return None

logger = logging.getLogger()
logger.setLevel(logging.INFO)

_tracer = init_otel(os.environ.get("OTEL_SERVICE_NAME", "ecs-cloudwatch-rca"))

AWS_REGION = os.environ.get("AWS_REGION", "us-east-1")

# CloudWatch accepts at most 500 metric queries in a single GetMetricData call.
MAX_QUERIES_PER_CALL = 500

# Guard against an unbounded discovery run in a large cluster.
MAX_SERVICES = int(os.environ.get("MAX_SERVICES", "100"))


# ---------------------------------------------------------------------------
# Metric definitions
#
# stat is the CloudWatch statistic. A metric listed twice with different
# statistics produces two queries, for example CPU average and maximum.
# ---------------------------------------------------------------------------
_ECS_METRICS: List[Dict[str, str]] = [
    {"name": "CPUUtilization", "stat": "Average"},
    {"name": "CPUUtilization", "stat": "Maximum"},
    {"name": "MemoryUtilization", "stat": "Average"},
    {"name": "MemoryUtilization", "stat": "Maximum"},
]

_ALB_METRICS: List[Dict[str, str]] = [
    {"name": "RequestCount", "stat": "Sum"},
    {"name": "TargetResponseTime", "stat": "Average"},
    {"name": "TargetResponseTime", "stat": "Maximum"},
    {"name": "HTTPCode_Target_5XX_Count", "stat": "Sum"},
    {"name": "HTTPCode_Target_4XX_Count", "stat": "Sum"},
]


def _elb_dimension_value(arn: Optional[str]) -> Optional[str]:
    """
    CloudWatch expects the trailing resource portion of an ELB ARN as the
    dimension value, not the full ARN.

      arn:aws:...:targetgroup/my-tg/abc123
        -> targetgroup/my-tg/abc123

      arn:aws:...:loadbalancer/app/my-alb/def456
        -> app/my-alb/def456
    """
    if not arn:
        return None
    resource = arn.split(":")[-1]
    if resource.startswith("loadbalancer/"):
        resource = resource[len("loadbalancer/"):]
    return resource


def _safe_id(prefix: str, index: int) -> str:
    """
    Build a query id that satisfies the GetMetricData rules: it must start
    with a lowercase letter and contain only letters, digits and underscores.
    Service names often contain hyphens, so an index is used instead of the
    name itself.
    """
    clean = re.sub(r"[^a-z0-9_]", "_", prefix.lower())
    return f"{clean}_{index}"


# ---------------------------------------------------------------------------
# Service discovery
# ---------------------------------------------------------------------------
def _list_cluster_services(ecs, cluster: str) -> List[str]:
    """Return every service name in the cluster, up to MAX_SERVICES."""
    names: List[str] = []
    paginator = ecs.get_paginator("list_services")
    for page in paginator.paginate(cluster=cluster):
        for arn in page.get("serviceArns", []):
            names.append(arn.split("/")[-1])
            if len(names) >= MAX_SERVICES:
                return names
    return names


def _describe_services(ecs, cluster: str, names: List[str]) -> Dict[str, Dict[str, Any]]:
    """
    Look up each service and extract its target group ARN.

    DescribeServices accepts at most 10 services per call, so the list is
    processed in batches.
    """
    out: Dict[str, Dict[str, Any]] = {}
    for i in range(0, len(names), 10):
        batch = names[i:i + 10]
        try:
            resp = ecs.describe_services(cluster=cluster, services=batch)
        except Exception as exc:
            logger.exception("describe_services failed for batch starting at %d", i)
            for n in batch:
                out[n] = {"error": str(exc)}
            continue

        for svc in resp.get("services", []):
            name = svc.get("serviceName")
            lbs = svc.get("loadBalancers") or []
            out[name] = {
                "target_group_arn": lbs[0].get("targetGroupArn") if lbs else None,
                "running_count": svc.get("runningCount"),
                "desired_count": svc.get("desiredCount"),
                "status": svc.get("status"),
            }

        for failure in resp.get("failures", []):
            arn = failure.get("arn", "")
            name = arn.split("/")[-1] if arn else "unknown"
            out[name] = {"error": failure.get("reason", "not_found")}

    return out


def _resolve_load_balancers(elbv2, target_group_arns: List[str]) -> Dict[str, str]:
    """
    Map each target group ARN to its load balancer ARN.

    DescribeTargetGroups accepts at most 20 ARNs per call.
    """
    mapping: Dict[str, str] = {}
    unique = [a for a in dict.fromkeys(target_group_arns) if a]

    for i in range(0, len(unique), 20):
        batch = unique[i:i + 20]
        try:
            resp = elbv2.describe_target_groups(TargetGroupArns=batch)
        except Exception:
            logger.exception("describe_target_groups failed for batch starting at %d", i)
            continue

        for tg in resp.get("TargetGroups", []):
            lb_arns = tg.get("LoadBalancerArns") or []
            if lb_arns:
                mapping[tg["TargetGroupArn"]] = lb_arns[0]

    return mapping


def _build_service_list(evt: Dict[str, Any], ecs, elbv2) -> Tuple[List[Dict[str, Any]], List[str]]:
    """
    Produce the list of services to query, each with the ARNs it needs.

    Returns (services, warnings).
    """
    cluster = evt.get("ecs_cluster_name") or os.environ.get("DEFAULT_ECS_CLUSTER", "")
    warnings: List[str] = []

    # Form 1: fully specified list. Nothing needs looking up.
    explicit = evt.get("services")
    if explicit and isinstance(explicit, list):
        out = []
        for s in explicit:
            if not isinstance(s, dict):
                continue
            out.append({
                "name": s.get("ecs_service_name") or s.get("name"),
                "target_group_arn": s.get("target_group_arn"),
                "load_balancer_arn": s.get("load_balancer_arn"),
            })
        return out, warnings

    # Form 2 and 3: names supplied, ARNs resolved from the ECS API.
    names: List[str] = []
    if evt.get("ecs_service_names"):
        names = [n for n in evt["ecs_service_names"] if n]
    elif evt.get("ecs_service_name"):
        names = [evt["ecs_service_name"]]
    elif os.environ.get("DEFAULT_ECS_SERVICE"):
        names = [os.environ["DEFAULT_ECS_SERVICE"]]

    # Form 4: discover every service in the cluster.
    if not names:
        if not evt.get("discover_services", True):
            return [], ["no services specified and discovery disabled"]
        if not cluster:
            return [], ["cannot discover services without a cluster name"]

        names = _list_cluster_services(ecs, cluster)
        if not names:
            return [], [f"no services found in cluster {cluster}"]
        if len(names) >= MAX_SERVICES:
            warnings.append(f"service list truncated at MAX_SERVICES={MAX_SERVICES}")

    # Optional substring filter, useful for narrowing a large cluster.
    name_filter = evt.get("service_filter")
    if name_filter:
        patterns = name_filter if isinstance(name_filter, list) else [name_filter]
        before = len(names)
        names = [n for n in names if any(p.lower() in n.lower() for p in patterns)]
        if not names:
            return [], [f"service_filter matched none of {before} services"]

    # Resolve target groups, then load balancers.
    details = _describe_services(ecs, cluster, names)

    tg_arns = [d.get("target_group_arn") for d in details.values() if d.get("target_group_arn")]
    lb_map = _resolve_load_balancers(elbv2, tg_arns) if tg_arns else {}

    # An explicit override applies to every service, which is useful when
    # they all sit behind the same load balancer.
    override_tg = evt.get("target_group_arn")
    override_lb = evt.get("load_balancer_arn")

    services: List[Dict[str, Any]] = []
    for name in names:
        d = details.get(name, {})
        if d.get("error"):
            warnings.append(f"{name}: {d['error']}")

        tg = override_tg or d.get("target_group_arn")
        lb = override_lb or (lb_map.get(tg) if tg else None)

        if tg and not lb:
            warnings.append(f"{name}: target group has no load balancer, ALB metrics skipped")

        services.append({
            "name": name,
            "target_group_arn": tg,
            "load_balancer_arn": lb,
            "running_count": d.get("running_count"),
            "desired_count": d.get("desired_count"),
        })

    return services, warnings


# ---------------------------------------------------------------------------
# Metric queries
# ---------------------------------------------------------------------------
def _build_queries(
    cluster: str,
    services: List[Dict[str, Any]],
    period: int,
) -> Tuple[List[Dict[str, Any]], Dict[str, Tuple[str, str, str]]]:
    """
    Build the MetricDataQueries list.

    Also returns a lookup from query id to (service name, metric name,
    statistic), used to reassemble the response.
    """
    queries: List[Dict[str, Any]] = []
    lookup: Dict[str, Tuple[str, str, str]] = {}
    counter = 0

    for svc in services:
        name = svc["name"]
        if not name:
            continue

        # ECS metrics need cluster and service dimensions.
        if cluster:
            for m in _ECS_METRICS:
                counter += 1
                qid = _safe_id("ecs", counter)
                lookup[qid] = (name, m["name"], m["stat"])
                queries.append({
                    "Id": qid,
                    "MetricStat": {
                        "Metric": {
                            "Namespace": "AWS/ECS",
                            "MetricName": m["name"],
                            "Dimensions": [
                                {"Name": "ClusterName", "Value": cluster},
                                {"Name": "ServiceName", "Value": name},
                            ],
                        },
                        "Period": period,
                        "Stat": m["stat"],
                    },
                    "ReturnData": True,
                })

        # ALB metrics need both target group and load balancer dimensions.
        tg = _elb_dimension_value(svc.get("target_group_arn"))
        lb = _elb_dimension_value(svc.get("load_balancer_arn"))
        if tg and lb:
            for m in _ALB_METRICS:
                counter += 1
                qid = _safe_id("alb", counter)
                lookup[qid] = (name, m["name"], m["stat"])
                queries.append({
                    "Id": qid,
                    "MetricStat": {
                        "Metric": {
                            "Namespace": "AWS/ApplicationELB",
                            "MetricName": m["name"],
                            "Dimensions": [
                                {"Name": "TargetGroup", "Value": tg},
                                {"Name": "LoadBalancer", "Value": lb},
                            ],
                        },
                        "Period": period,
                        "Stat": m["stat"],
                    },
                    "ReturnData": True,
                })

    return queries, lookup


def _run_queries(
    cw,
    queries: List[Dict[str, Any]],
    start: datetime,
    end: datetime,
) -> Dict[str, Dict[str, Any]]:
    """
    Execute the queries in batches and return raw results keyed by query id.

    Each batch is paginated because CloudWatch returns a NextToken when the
    result set is large.
    """
    results: Dict[str, Dict[str, Any]] = {}

    for i in range(0, len(queries), MAX_QUERIES_PER_CALL):
        batch = queries[i:i + MAX_QUERIES_PER_CALL]
        next_token = None

        while True:
            kwargs = {
                "MetricDataQueries": batch,
                "StartTime": start,
                "EndTime": end,
                "ScanBy": "TimestampAscending",
            }
            if next_token:
                kwargs["NextToken"] = next_token

            resp = cw.get_metric_data(**kwargs)

            for r in resp.get("MetricDataResults", []):
                qid = r["Id"]
                entry = results.setdefault(qid, {"timestamps": [], "values": []})
                entry["timestamps"].extend(t.isoformat() for t in r.get("Timestamps", []))
                entry["values"].extend(r.get("Values", []))

            next_token = resp.get("NextToken")
            if not next_token:
                break

    return results


def _assemble(
    services: List[Dict[str, Any]],
    lookup: Dict[str, Tuple[str, str, str]],
    raw: Dict[str, Dict[str, Any]],
) -> Dict[str, Dict[str, Any]]:
    """
    Reshape raw query results into a per-service structure.

    Statistics for the same metric are merged, so CPUUtilization holds both
    Average and Maximum rather than appearing twice.
    """
    per_service: Dict[str, Dict[str, Any]] = {
        s["name"]: {
            "service": s["name"],
            "target_group_arn": s.get("target_group_arn"),
            "load_balancer_arn": s.get("load_balancer_arn"),
            "running_count": s.get("running_count"),
            "desired_count": s.get("desired_count"),
            "metrics": {},
            "summary": {},
        }
        for s in services if s.get("name")
    }

    for qid, (svc_name, metric_name, stat) in lookup.items():
        if svc_name not in per_service:
            continue

        data = raw.get(qid, {"timestamps": [], "values": []})
        values = data["values"]

        entry = per_service[svc_name]["metrics"].setdefault(
            metric_name, {"datapoint_count": 0, "stats": {}}
        )
        entry["datapoint_count"] = max(entry["datapoint_count"], len(values))
        entry["stats"][stat] = {
            "latest": values[-1] if values else None,
            "min": min(values) if values else None,
            "max": max(values) if values else None,
            "avg": round(sum(values) / len(values), 6) if values else None,
            "count": len(values),
        }

    # The summary carries the headline number per metric: the average for a
    # gauge, the total for a counter.
    for svc_name, block in per_service.items():
        for metric_name, m in block["metrics"].items():
            stats = m["stats"]
            if "Sum" in stats and stats["Sum"]["count"]:
                block["summary"][metric_name] = round(
                    sum_or_zero(stats["Sum"]), 4
                )
            elif "Average" in stats and stats["Average"]["avg"] is not None:
                block["summary"][metric_name] = round(stats["Average"]["avg"], 4)

    return per_service


def sum_or_zero(stat_block: Dict[str, Any]) -> float:
    """Total for a counter metric, derived from the per-period sums."""
    avg = stat_block.get("avg")
    count = stat_block.get("count") or 0
    return (avg or 0.0) * count


def _parse_iso8601(val: Optional[str]) -> Optional[datetime]:
    if not val:
        return None
    return datetime.fromisoformat(val.replace("Z", "+00:00"))


def _resolve_event(event: Dict[str, Any]) -> Dict[str, Any]:
    """
    Normalise the incoming event.

    Supports a direct Lambda invocation, an AgentCore Runtime payload, and
    nested forms such as {"payload": {...}} or {"input": {...}}.
    """
    if not isinstance(event, dict):
        return {}
    payload = event.get("payload") or event.get("data") or event.get("input") or event
    if not isinstance(payload, dict):
        payload = event
    return payload


def lambda_handler(event: Dict[str, Any], context: Any = None) -> Dict[str, Any]:
    print("Incoming Event:", json.dumps(event, default=str))
    evt = _resolve_event(event)

    cluster = evt.get("ecs_cluster_name") or os.environ.get("DEFAULT_ECS_CLUSTER", "")
    if not cluster:
        return {
            "passed": False,
            "error": "ecs_cluster_name is required",
            "services": {},
        }

    # CloudWatch rejects a period below 60 seconds for these namespaces.
    period = int(evt.get("period") or os.environ.get("DEFAULT_PERIOD_SECONDS", "60"))
    if period < 60:
        period = 60

    now = datetime.now(timezone.utc)
    end_dt = _parse_iso8601(evt.get("end_time")) or now
    start_dt = _parse_iso8601(evt.get("start_time")) or (now - timedelta(minutes=15))
    if start_dt >= end_dt:
        start_dt = end_dt - timedelta(minutes=15)

    # Region is set explicitly. Without it the container can raise
    # NoRegionError when no default is present in the environment.
    ecs = boto3.client("ecs", region_name=AWS_REGION)
    elbv2 = boto3.client("elbv2", region_name=AWS_REGION)
    cw = boto3.client("cloudwatch", region_name=AWS_REGION)

    services, warnings = _build_service_list(evt, ecs, elbv2)
    if not services:
        return {
            "passed": False,
            "error": "no services resolved",
            "warnings": warnings,
            "ecs_cluster": cluster,
            "services": {},
        }

    queries, lookup = _build_queries(cluster, services, period)
    if not queries:
        return {
            "passed": False,
            "error": "no metric queries built",
            "warnings": warnings,
            "ecs_cluster": cluster,
            "services": {},
        }

    print(f"Querying {len(queries)} metrics across {len(services)} services")

    try:
        if _tracer:
            with _tracer.start_as_current_span("cloudwatch.get_metric_data"):
                raw = _run_queries(cw, queries, start_dt, end_dt)
        else:
            raw = _run_queries(cw, queries, start_dt, end_dt)
    except Exception as exc:
        logger.exception("GetMetricData failed")
        return {
            "passed": False,
            "error": str(exc),
            "warnings": warnings,
            "ecs_cluster": cluster,
            "services": {},
        }

    per_service = _assemble(services, lookup, raw)

    # Services with no datapoints at all are usually a naming or ARN problem,
    # so they are called out rather than left silently empty.
    empty = [
        name for name, block in per_service.items()
        if not any(m["datapoint_count"] for m in block["metrics"].values())
    ]
    if empty:
        warnings.append(f"no datapoints for: {', '.join(empty)}")

    out: Dict[str, Any] = {
        "passed": True,
        "agent": "ecs-cloudwatch-rca",
        "ecs_cluster": cluster,
        "service_count": len(services),
        "query_count": len(queries),
        "window": {
            "start": start_dt.isoformat(),
            "end": end_dt.isoformat(),
            "period": period,
        },
        "services": per_service,
        "warnings": warnings,
        "errors": [],
    }

    print("Response services:", len(per_service), "warnings:", len(warnings))
    return out


if __name__ == "__main__":
    import argparse

    parser = argparse.ArgumentParser(description="Run the ECS CloudWatch agent locally")
    parser.add_argument("--cluster", default=os.environ.get("DEFAULT_ECS_CLUSTER", ""))
    parser.add_argument("--services", default="", help="Comma-separated names; omit to discover")
    parser.add_argument("--filter", default="", help="Substring filter on service names")
    parser.add_argument("--start", default="", help="ISO-8601 start time")
    parser.add_argument("--end", default="", help="ISO-8601 end time")
    parser.add_argument("--period", type=int, default=60)
    args = parser.parse_args()

    evt: Dict[str, Any] = {"ecs_cluster_name": args.cluster, "period": args.period}
    if args.services:
        evt["ecs_service_names"] = [s.strip() for s in args.services.split(",") if s.strip()]
    if args.filter:
        evt["service_filter"] = args.filter
    if args.start:
        evt["start_time"] = args.start
    if args.end:
        evt["end_time"] = args.end

    print(json.dumps(lambda_handler(evt, None), indent=2, default=str))
