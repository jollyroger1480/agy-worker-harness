#!/usr/bin/env python3
"""Antigravity PreToolUse hook for `invoke_subagent`.

Routes every subagent call to the agy worker for its job type and pins the tier
alias from routing.json (agy only accepts inherit|flash|pro|flash_lite for Model).
Code/security reviews go to the read-only agy-code-reviewer / agy-security-reviewer.
Self-contained chores are refused here and pointed at the free lane (`swarm`, or inline).
A read/lookup job that asks for an expensive model needs `AGY-REASON:`.
Same rules as guard_agent_model.py in claude-code-worker-harness.
One level only: a call from inside a sub-agent or a swarm job is denied; only the leader delegates.

Strict Antigravity PreToolUse output schema (protojson camelCase):
  {"decision": "allow"|"deny", "reason": "...", "overwrite": {...}}
"""

from __future__ import annotations

import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))

from router_lib import (
    LEAF_REASON,
    is_leaf,
    canonical_worker_type,
    classify,
    has_reason,
    is_expensive,
    role_label,
    swarm_hint,
    is_passthrough,
    load_routing,
    normalize_model,
    role_model,
    task_head,
    task_text,
)

TARGET_TOOLS = {"invoke_subagent"}
CHEAP_ROLES = {"read", "lookup"}
CARBON_ROLES = {"carbon_architect", "carbon_engineer"}


def emit(decision: str, reason: str, overwrite: dict | None = None) -> None:
    out: dict = {"decision": decision, "reason": reason}
    if overwrite:
        out["overwrite"] = overwrite
    json.dump(out, sys.stdout)
    sys.stdout.write("\n")


def main() -> int:
    raw = sys.stdin.read()
    if not raw.strip():
        return 0
    payload = json.loads(raw)
    tool_call = payload.get("toolCall") or {}
    if tool_call.get("name") not in TARGET_TOOLS:
        return 0

    # One level only: a sub-agent or a swarm-launched agy does not start sub-agents.
    if is_leaf(payload):
        emit("deny", LEAF_REASON)
        return 0

    args = dict(tool_call.get("args") or {})
    routing = load_routing()

    subagent_type = str(args.get("TypeName") or "").strip()
    raw_model = str(args.get("Model") or "").strip()
    requested_model = normalize_model(raw_model, routing)

    # Leave passthrough subagents (e.g., image-generator) untouched.
    if is_passthrough(subagent_type, routing):
        return 0

    text = task_text(args)
    head = task_head(args)
    role = classify(text, subagent_type, routing, head)
    token = str(routing.get("reason_token") or "AGY-REASON:")

    # 1. Self-contained chores: the free lane (no agy quota), not an agy subagent.
    if role == "free_lane" or subagent_type in {"agy-free-lane", "free-lane", "lowtier"}:
        if not has_reason(text, routing):
            emit(
                "deny",
                "agy-harness: self-contained chores go to the free lane, not an agy subagent. "
                "Run `swarm -k ideas \"<prompt>\"` (text) or "
                "`swarm -k code -C <repo> --edit \"<task>\"` (repo work), or do it inline if swarm is not set up. "
                f"To force an agy subagent anyway, put `{token} <reason>` in Prompt.",
            )
            return 0
        role = "read"

    # 2. Opt-in Carbon specialists: never allowed without explicit AGY-REASON:, always pinned to Gemini Carbon (High).
    if role in CARBON_ROLES:
        target_type = canonical_worker_type(role, text, subagent_type)
        target_model = role_model(role, routing)
        if not has_reason(text, routing):
            alt = (
                "`agy-architect` (or `agy-exec` / `swarm -k code` for code)"
                if role == "carbon_architect"
                else "`agy-exec` or `swarm -k code` (or `agy-architect` for design)"
            )
            emit(
                "deny",
                f"agy-harness: `{target_type}` spends the leader's Gemini Carbon quota. "
                f"Use {alt}, or add `{token} <why>` to Prompt for complex architecture or optimization work.",
            )
            return 0
        overwrite: dict = {"Model": target_model}
        if subagent_type != target_type:
            overwrite["TypeName"] = target_type
        emit(
            "allow",
            f"agy-harness: explicit `{target_type}` override allowed with `{token}` (Model={target_model}).",
            overwrite=overwrite,
        )
        return 0

    # 3. Reviews run on the read-only reviewer agents (checked by keyword_role before execution).

    # 4. Guard against forcing Neon/Carbon/pro on cheap read/lookup jobs without AGY-REASON:.
    if role in CHEAP_ROLES and raw_model and is_expensive(raw_model, routing):
        if not has_reason(text, routing):
            target_type = canonical_worker_type(role, text, subagent_type)
            target_model = role_model(role, routing)
            emit(
                "deny",
                f"agy-harness: this is `{role}` work. Use `{target_type}` (Model={target_model}), "
                f"not `{requested_model}`, or the free lane `{swarm_hint(role)}`. "
                f"If the heavy model is truly needed, add `{token} <one-line reason>` to Prompt.",
            )
            return 0
        # Explicit AGY-REASON: keep the caller's pick, only fixed to a value agy accepts.
        if requested_model != raw_model:
            emit("allow", f"agy-harness: Model `{raw_model}` -> `{requested_model}` (agy accepts tier aliases only).",
                 overwrite={"Model": requested_model})
        return 0

    # Explicit AGY-REASON: with no clear role -> honor the caller's request (Model fixed to an alias).
    if has_reason(text, routing) and not role:
        if requested_model != raw_model:
            emit("allow", f"agy-harness: Model `{raw_model}` -> `{requested_model}` (agy accepts tier aliases only).",
                 overwrite={"Model": requested_model})
        return 0

    # Default unclassified generic `self` spawns to `read` so vague spawns don't burn flagship quota.
    if not role:
        role = "read"

    target_type = canonical_worker_type(role, text, subagent_type)
    target_model = role_model(role, routing)

    overwrite: dict = {}
    # Preserve `research` if caller explicitly asked for built-in read-only research and role is read/lookup,
    # otherwise assign our specialized `agy-*` custom worker.
    if target_type and subagent_type != target_type:
        if not (subagent_type == "research" and role in CHEAP_ROLES):
            overwrite["TypeName"] = target_type

    # Pin the tier alias from routing.json unless the caller gave AGY-REASON: with an explicit model.
    keep_pick = has_reason(text, routing) and requested_model and requested_model != "inherit"
    if target_model and requested_model != target_model and not keep_pick:
        overwrite["Model"] = target_model
    elif requested_model != raw_model:
        # Same tier (or an AGY-REASON: pick) but given as a display name/id: agy would refuse it.
        overwrite["Model"] = requested_model

    if not overwrite:
        return 0

    final_type = overwrite.get("TypeName", subagent_type)
    final_model = overwrite.get("Model", raw_model or "inherit")
    reason = f"agy-harness routed `{role}` -> {final_type} (Model={final_model}; meant for {role_label(role, routing)})."
    if role in ("execution", "fast_code"):
        reason += f" Free lane first next time: `{swarm_hint(role)}`."
    emit("allow", reason, overwrite=overwrite)
    return 0


if __name__ == "__main__":
    try:
        raise SystemExit(main())
    except Exception as exc:
        sys.stderr.write(f"agy-harness guard_subagent error: {exc}\n")
        raise SystemExit(0)
