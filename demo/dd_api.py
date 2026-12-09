"""A Datadog-compatible query API, served over real TLS on api.dd.local.

It answers /api/v1/query from the metrics the real k6 runs actually produced,
so the regression agent fetches them exactly as it would from Datadog.
"""
import json
import os
import re
import time

from flask import Flask, jsonify, request

import os as _os
_HERE = _os.path.dirname(_os.path.abspath(__file__))


def _here(*parts):
    return _os.path.join(_HERE, *parts)

app = Flask(__name__)
STORE = os.environ.get("DD_STORE", _here("dd_metrics.json"))


def load():
    with open(STORE) as f:
        return json.load(f)


@app.get("/api/v1/query")
def query():
    if not request.headers.get("DD-API-KEY") or not request.headers.get("DD-APPLICATION-KEY"):
        return jsonify(errors=["Forbidden"]), 403

    q = request.args.get("query", "")
    m = re.search(r"(?:avg|max|min|sum):([a-zA-Z0-9_.]+)", q)
    if not m:
        return jsonify(status="ok", series=[])

    metric = m.group(1)
    value = load().get(metric)
    if value is None:
        return jsonify(status="ok", series=[])

    to_ts = int(request.args.get("to", time.time()))
    from_ts = int(request.args.get("from", to_ts - 900))
    points = [[(from_ts + i * (to_ts - from_ts) // 5) * 1000, value] for i in range(6)]
    return jsonify(status="ok", query=q, series=[{
        "metric": metric, "scope": "*", "expression": q,
        "pointlist": points, "length": len(points),
    }])


if __name__ == "__main__":
    app.run(host="127.0.0.1", port=443, threaded=True,
            ssl_context=(_here("certs", "dd.crt"), _here("certs", "dd.key")))
