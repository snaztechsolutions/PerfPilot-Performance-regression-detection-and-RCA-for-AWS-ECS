"""Translate a real k6 summary into the metric names the agent queries."""
import json, sys

src, dst = sys.argv[1], sys.argv[2]
m = json.load(open(src))["metrics"]
out = {
    "k6.http_req_duration.p95": round(m["http_req_duration"]["p(95)"], 3),
    "k6.http_req_duration.avg": round(m["http_req_duration"]["avg"], 3),
    "k6.checkout_duration.p95": round(m["checkout_duration"]["p(95)"], 3),
    "k6.error_rate.pct": round(m["error_rate"]["value"] * 100, 3),
    "k6.http_reqs.rate": round(m["http_reqs"]["rate"], 3),
}
json.dump(out, open(dst, "w"), indent=2)
print(json.dumps(out, indent=2))
