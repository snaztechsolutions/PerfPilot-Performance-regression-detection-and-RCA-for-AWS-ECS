"""Tiny service under test: a stand-in for one ECS service behind an ALB."""
import os, random, time
from flask import Flask, jsonify

app = Flask(__name__)
SLOW_MS = int(os.environ.get("SLOW_MS", "0"))
ERROR_RATE = float(os.environ.get("ERROR_RATE", "0"))


def _work():
    time.sleep((8 + random.random() * 14 + SLOW_MS) / 1000.0)


@app.get("/health")
def health():
    return jsonify(status="ok")


@app.get("/api/data")
def data():
    _work()
    if random.random() < ERROR_RATE:
        return jsonify(error="upstream timeout"), 500
    return jsonify(items=[{"id": i} for i in range(20)])


@app.get("/api/cart")
def cart():
    _work()
    return jsonify(lines=3, total=84.20)


@app.get("/api/checkout")
def checkout():
    _work()
    _work()
    if random.random() < ERROR_RATE:
        return jsonify(error="cache miss storm"), 500
    return jsonify(order_id="o-9f3c1ab", status="confirmed")


if __name__ == "__main__":
    app.run(host="127.0.0.1", port=8081, threaded=True)
