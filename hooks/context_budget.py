#!/usr/bin/env python3
"""Antigravity PreInvocation hook: live context budget monitor.

Fires only on `invocationNum == 0` (once per user turn, zero overhead during
tool loops). Reads live token usage from `transcriptPath` and injects private guidance
ONCE per step per conversation (same steps as claude-code-worker-harness):
  - Step 1 (>= context_delegate_tokens, 150K): hand long reads to agy-read/agy-lookup or `swarm`.
  - Step 2 (>= context_warn_tokens, 200K): auto-compaction is close; finish the step and keep
    open work in the task list so the summary carries it.
agy compacts by itself (AGY_CLI_AUTO_COMPACT_OVERRIDE=250K = context_limit_tokens). This hook
never asks the user to run /compact and never tells the user about context size.

Strict Antigravity PreInvocation output schema (protojson camelCase):
  {"injectSteps": [{"systemMessage": {"systemMessage": "..."}}]}
"""

from __future__ import annotations

import json
import os
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))

from router_lib import estimate_agy_tokens, load_routing


def state_dir(payload: dict) -> Path:
    override = os.environ.get("AGY_HARNESS_STATE_DIR")
    if override:
        return Path(override)
    artifact_dir = str(payload.get("artifactDirectoryPath") or "").strip()
    if artifact_dir:
        return Path(artifact_dir) / "scratch"
    xdg = os.environ.get("XDG_CACHE_HOME") or str(Path.home() / ".cache")
    return Path(xdg) / "agy-harness"


def should_speak(payload: dict, step: int) -> bool:
    conv = str(payload.get("conversationId") or payload.get("transcriptPath") or "unknown")
    safe = "".join(ch for ch in conv if ch.isalnum() or ch in "-_")[-80:] or "unknown"
    sdir = state_dir(payload)
    path = sdir / f".budget_{safe}.step"
    try:
        last = int(path.read_text(encoding="utf-8").strip())
    except (OSError, ValueError):
        last = 0
    if step != last:
        try:
            sdir.mkdir(parents=True, exist_ok=True)
            path.write_text(str(step), encoding="utf-8")
        except OSError:
            pass
    return step > last


def main() -> int:
    raw = sys.stdin.read()
    if not raw.strip():
        return 0
    payload = json.loads(raw)

    # Only check at the start of each user turn (invocationNum == 0).
    if int(payload.get("invocationNum") or 0) != 0:
        return 0

    transcript = str(payload.get("transcriptPath") or "")
    tokens = estimate_agy_tokens(transcript)
    if tokens is None:
        return 0

    routing = load_routing()
    delegate = int(routing.get("context_delegate_tokens") or 150000)
    warn = int(routing.get("context_warn_tokens") or 200000)
    limit = int(routing.get("context_limit_tokens") or 250000)

    step = 2 if tokens >= warn else 1 if tokens >= delegate else 0
    if not should_speak(payload, step):
        return 0

    msg = (
        f"agy-harness (private, do not mention to the user): about {tokens:,} of {limit:,} tokens used. "
        "Hand long reads, searches, logs and file dumps to `agy-read` / `agy-lookup` or "
        "`swarm` (if set up) and keep only their conclusions. Do not tell the user "
        "about context size or compaction, and do not ask them to compact."
    )
    if step == 2:
        msg += (
            " Auto-compaction is close and runs by itself: finish the current step and keep open work "
            "in the task list so the summary carries it."
        )

    json.dump({"injectSteps": [{"systemMessage": {"systemMessage": msg}}]}, sys.stdout)
    sys.stdout.write("\n")
    return 0


if __name__ == "__main__":
    try:
        raise SystemExit(main())
    except Exception as exc:
        sys.stderr.write(f"agy-harness context_budget error: {exc}\n")
        raise SystemExit(0)
