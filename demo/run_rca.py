#!/usr/bin/env python3
"""Invoke the RCA agent for the window the regression agent flagged."""
import contextlib
import io
import json
import os
import sys
import textwrap

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "agents", "rca"))

from rca_worker import lambda_handler  # noqa: E402

RESET, BOLD, DIM = "\033[0m", "\033[1m", "\033[2m"
RED, GREEN, YELLOW, CYAN = "\033[31m", "\033[32m", "\033[33m", "\033[36m"


def wrap(text, indent="    "):
    return "\n".join(textwrap.wrap(text, 86, initial_indent=indent,
                                   subsequent_indent=indent))


def main():
    base, head = open(os.environ.get("DEMO_SHAS", "shas.txt")).read().split()
    with contextlib.redirect_stdout(io.StringIO()):
        out = lambda_handler({
            "repo_full_name": os.environ.get("DEMO_REPO", "acme/checkout-api"),
            "base_sha": base,
            "head_sha": head,
            "files": ["src/cache/redis_client.ts", "src/checkout/handler.ts"],
            "regression_context": json.load(open("regression_context.json")),
        })

    cmp_ = out.get("compare", {})
    rca = out.get("rca", {})

    print()
    print(f"{BOLD}compare{RESET}   {base[:7]}..{head[:7]}   "
          f"ahead by {cmp_.get('ahead_by')}   "
          f"github_error {GREEN if out.get('github_error') is None else RED}"
          f"{out.get('github_error')}{RESET}")
    print(f"{BOLD}changed{RESET}")
    for f in cmp_.get("files_changed") or []:
        print(f"    {YELLOW}{f['filename']:<40}{RESET}"
              f"{DIM}+{f.get('additions', 0)} -{f.get('deletions', 0)}{RESET}")

    print(f"\n{BOLD}{CYAN}summary{RESET}")
    print(wrap(rca.get("summary", "")))

    print(f"\n{BOLD}likely causes{RESET}")
    for c in rca.get("likely_causes", []):
        print(wrap(f"- {c}", indent="    "))

    print(f"\n{BOLD}{GREEN}recommended actions{RESET}")
    for a in rca.get("recommended_actions", []):
        print(wrap(f"- {a}", indent="    "))

    print(f"\n{DIM}  commits to review: "
          f"{', '.join(rca.get('commits_to_review', []))}{RESET}")
    print()
    return 0


if __name__ == "__main__":
    sys.exit(main())
