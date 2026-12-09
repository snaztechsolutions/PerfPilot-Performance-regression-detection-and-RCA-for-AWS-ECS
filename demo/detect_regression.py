#!/usr/bin/env python3
"""Invoke the regression agent and print its verdict as a table."""
import contextlib
import io
import json
import os
import sys

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "agents", "regression"))

from regression_worker import lambda_handler  # noqa: E402

RESET, BOLD, DIM = "\033[0m", "\033[1m", "\033[2m"
RED, GREEN, YELLOW = "\033[31m", "\033[32m", "\033[33m"


def main():
    event = {
        "repo_full_name": os.environ.get("DEMO_REPO", "acme/checkout-api"),
        "ref": "main",
        "head_sha": sys.argv[1] if len(sys.argv) > 1 else "",
    }
    with contextlib.redirect_stdout(io.StringIO()):
        out = lambda_handler(event)

    if out.get("baseline_seeded"):
        print(f"\n{GREEN}baseline seeded{RESET} for {out['repo_key']} "
              f"({len(out['metrics'])} metrics)\n")
        return 0

    deltas = out.get("metrics_delta", {})
    reasons = " ".join(out.get("reasons", []))
    print()
    print(f"baseline  {out['repo_key']}  run {out.get('baseline_run_id')}")
    print(f"current   window {out['query_window']['from']} .. {out['query_window']['to']}")
    print()

    head = (f"{'Metric':<28}{'Baseline':>12}{'Current':>12}"
            f"{'Delta':>12}{'Verdict':>10}")
    print(BOLD + head + RESET)
    print("-" * len(head))

    for name in sorted(deltas):
        d = deltas[name]
        pct = d["delta_pct"]
        failed = name in reasons
        colour = RED if failed else GREEN
        delta = f"{pct:+.1f}%" if d["baseline"] else f"{d['delta']:+.2f}"
        print(f"{name:<28}{d['baseline']:>12.3f}{d['current']:>12.3f}"
              f"{colour}{delta:>12}{('FAIL' if failed else 'pass'):>10}{RESET}")
    print()

    if out.get("regression"):
        print(f"{RED}{BOLD}  REGRESSION DETECTED  {RESET}  "
              f"{len([n for n in deltas if n in reasons])} of {len(deltas)} metrics breached")
        print(f"{DIM}  handing the window and the failing metrics to the RCA agent{RESET}")
    else:
        print(f"{GREEN}{BOLD}  NO REGRESSION  {RESET}")

    warn = out.get("datadog_warnings") or []
    if warn:
        print(f"\n{DIM}  warnings: {', '.join(warn)}{RESET}")
    print()
    return 0


if __name__ == "__main__":
    sys.exit(main())
