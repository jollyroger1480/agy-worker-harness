#!/usr/bin/env python3
"""Antigravity SessionStart hook: one compact routing summary, built from routing.json.

Zero network calls. Lists the leader, the agy worker tiers and the free lane (swarm), if installed.
"""

from __future__ import annotations

import json
import shutil
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))

from router_lib import load_routing, worker_row


def _bin_exists(name: str) -> bool:
    if shutil.which(name):
        return True
    home = Path.home()
    return any((d / name).is_file() for d in (home / "bin", home / ".local" / "bin"))


def main() -> int:
    _ = sys.stdin.read()
    routing = load_routing()
    lead = worker_row("commander", routing) or {}
    parts = []
    for role, agent in (
        ("architect", "agy-architect"),
        ("review", "agy-code-reviewer/agy-security-reviewer"),
        ("execution", "agy-exec"),
        ("fast_code", "agy-fast-coder"),
        ("read", "agy-read"),
        ("lookup", "agy-lookup"),
    ):
        row = worker_row(role, routing) or {}
        parts.append(f"{agent} ({row.get('agent_tier')}, effort {row.get('effort')})")
    if _bin_exists("swarm"):
        free = (
            "All Gemini workers share the leader's weekly pool, so bounded jobs go to the free lane first: "
            "`swarm -k code -C <repo> --edit \"...\"` (repo work) or `swarm -k ideas \"...\"` (text), "
            "naming a worker other than agy with `-w` when needed; `swarm --probe` shows who is up. "
        )
    else:
        free = "All Gemini workers share the leader's weekly pool. Free lane: off (swarm not installed). "
    msg = (
        f"[agy-harness] Leader = {lead.get('model', 'Gemini Carbon (High)')}: plan, judge, final answer. "
        + free
        + f"agy subagents: {' | '.join(parts)}. "
        "Override the router with `AGY-REASON: <why>` in the subagent Prompt."
    )
    json.dump({"injectSteps": [{"systemMessage": {"systemMessage": msg}}]}, sys.stdout)
    sys.stdout.write("\n")
    return 0


if __name__ == "__main__":
    try:
        raise SystemExit(main())
    except Exception as exc:
        sys.stderr.write(f"agy-harness session_banner error: {exc}\n")
        raise SystemExit(0)
