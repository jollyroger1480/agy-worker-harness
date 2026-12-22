#!/usr/bin/env python3
"""Antigravity PreToolUse hook for `run_command`.

Guards against:
  0. A worker starting more workers (one level only): inside an agy sub-agent
     (conversationId != rootConversationId) or a swarm job (AGY_HARNESS_LEAF=1 or
     SWARM_LEAF=1), a command that runs a worker CLI in command position is denied.
  1. Self-matching `until/while ... pgrep -f` / `pkill -f` wait loops that hang forever.
  2. `swarm` calls that would land on the `agy` worker first: that worker spends the same
     Gemini pool as the Carbon leader, so a "free" job would eat the leader's quota. On by
     default. Turn it off with "block_self": false under "swarm" in routing.json, or skip it
     for one call (prefix `AGY_SWARM_SELF=1`) or a whole session (export AGY_SWARM_SELF=1).
  3. Your own deny list: `shell_deny` in routing.json, a list of
     {"pattern": regex, "reason": text, "override": "ENV=1"} entries (empty by default).

swarm is the free-worker dispatcher in swarm/ (the same one claude-code-worker-harness
ships). This hook reads its lanes and worker checks read-only. Without swarm, rule 2 does
nothing.

Strict Antigravity PreToolUse output schema (protojson camelCase):
  {"decision": "deny", "reason": "..."}
"""

from __future__ import annotations

import importlib.machinery
import importlib.util
import json
import os
import re
import shlex
import shutil
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))

from router_lib import LEAF_REASON, is_leaf, load_routing, starts_worker

SELF_WAIT_RE = re.compile(
    r"\b(?:until|while)\b[^;\n]*?\b(?:pgrep|pkill)\s+(?:-[A-Za-z]+\s+)*-[A-Za-z]*f[A-Za-z]*\s+"
    r"(?:-[A-Za-z]+\s+)*(\"[^\"]*\"|'[^']*'|\S+)"
)

# Command position: start, after a separator, or after env assignments / timeout / nohup.
CMD_POS = r"(?:^|[;&|(]\s*|\b(?:timeout\s+\S+|nohup|env|exec|then|do)\s+|\b\w+=\S*\s+)"
SWARM_RE = re.compile(CMD_POS + r"((?:\S*/)?swarm\b[^\n;|&]*)")


def deny(reason: str) -> None:
    json.dump({"decision": "deny", "reason": reason}, sys.stdout)
    sys.stdout.write("\n")


def _swarm_candidates() -> list[Path]:
    override = os.environ.get("AGY_SWARM_PY")
    if override:
        return [Path(override)]
    found = shutil.which("swarm")
    paths = [Path(found)] if found else []
    paths.append(Path.home() / ".local" / "bin" / "swarm")
    paths.append(Path(__file__).resolve().parent.parent / "swarm" / "swarm.py")
    return paths


def _swarm_module():
    """Load the installed swarm read-only for its config, lanes and worker checks."""
    for path in _swarm_candidates():
        try:
            real = path.resolve()
            if not real.is_file():
                continue
            loader = importlib.machinery.SourceFileLoader("agy_swarm_ref", str(real))
            spec = importlib.util.spec_from_loader("agy_swarm_ref", loader)
            mod = importlib.util.module_from_spec(spec)
            loader.exec_module(mod)
            return mod
        except Exception:
            continue
    return None


def swarm_lands_on_self(segment: str, self_worker: str) -> str:
    """Return a reason if this swarm call would run the agy worker first, else ''."""
    try:
        argv = shlex.split(segment)
    except ValueError:
        return ""
    if not argv or Path(argv[0]).name != "swarm":
        return ""
    args = argv[1:]
    if any(a in ("--probe", "--batch", "--dry-run", "-h", "--help") for a in args):
        return ""
    worker = kind = None
    edit = False
    prompt_parts: list[str] = []
    i = 0
    while i < len(args):
        a = args[i]
        if a in ("-w", "--worker") and i + 1 < len(args):
            worker = args[i + 1]
            i += 2
            continue
        if a in ("-k", "--kind") and i + 1 < len(args):
            kind = args[i + 1]
            i += 2
            continue
        if a in ("-C", "--dir", "--fanout", "--timeout", "--parallel") and i + 1 < len(args):
            i += 2
            continue
        if a == "--edit":
            edit = True
        if a.startswith("-"):
            i += 1
            continue
        prompt_parts.append(a)
        i += 1
    if worker:
        return f"`-w {self_worker}`" if worker == self_worker else ""
    mod = _swarm_module()
    if mod is None:
        return ""
    try:
        cfg = mod.load()
        kind = kind or mod.guess_kind(" ".join(prompt_parts))
        lane = cfg["lanes"].get(kind) or cfg["lanes"]["ideas"]
        if edit:
            lane = [n for n in lane if cfg["workers"].get(n, {}).get("argv_edit")]
        check = getattr(mod, "available", None)

        def up(name: str) -> bool:
            if check is None:
                return True
            try:  # no ssh probe of remote workers inside a 5 s hook
                return check(name, cfg, probe_remote=False)[0]
            except TypeError:  # an older swarm without probe_remote
                return check(name, cfg)[0]
        first = next((n for n in lane if up(n)), None)
    except Exception:
        return ""
    if first == self_worker:
        return f"the first available worker in lane `{kind}` is `{self_worker}`"
    return ""


def main() -> int:
    raw = sys.stdin.read()
    if not raw.strip():
        return 0
    payload = json.loads(raw)
    tool_call = payload.get("toolCall") or {}
    if tool_call.get("name") != "run_command":
        return 0

    cmd = str((tool_call.get("args") or {}).get("CommandLine") or "")
    if not cmd.strip():
        return 0

    # 0. One level only: inside a sub-agent or a swarm job, no new workers.
    if is_leaf(payload) and starts_worker(cmd):
        deny(LEAF_REASON)
        return 0

    # 1. Self-matching pgrep/pkill -f wait loops.
    for match in SELF_WAIT_RE.finditer(cmd):
        pattern = match.group(1)
        if "[" in pattern:
            continue
        deny(
            f"agy-harness: Blocked self-matching wait loop (`pgrep -f {pattern}` matches its own shell "
            "and hangs forever). Use a background task (`WaitMsBeforeAsync`), `tail --pid=$PID -f /dev/null`, "
            "or a bracket pattern like `pgrep -f \"[m]yjob.py\"`."
        )
        return 0

    routing = load_routing()

    # 2. swarm work that would run on the agy worker = the leader's own Gemini pool.
    swarm_cfg = routing.get("swarm") or {}
    self_worker = str(swarm_cfg.get("self_worker") or "agy")
    block_self = swarm_cfg.get("block_self", True) is not False
    if block_self and os.environ.get("AGY_SWARM_SELF") != "1" and "AGY_SWARM_SELF=1" not in cmd:
        for m in SWARM_RE.finditer(cmd):
            why = swarm_lands_on_self(m.group(1), self_worker)
            if why:
                deny(
                    f"agy-harness: this swarm call runs the {self_worker} worker first ({why}); it spends the "
                    "same Gemini pool as the Carbon leader. Name another worker with `-w <name>` "
                    "(`swarm --probe` lists them), or use an agy sub-agent. "
                    "Prefix `AGY_SWARM_SELF=1` to run it anyway."
                )
                return 0

    # 3. The user's own deny list.
    for rule in routing.get("shell_deny") or []:
        try:
            pattern = re.compile(str(rule.get("pattern") or ""), re.I)
        except re.error:
            continue
        if not pattern.pattern or not pattern.search(cmd):
            continue
        override = str(rule.get("override") or "")
        if override and override in cmd:
            continue
        reason = f"agy-harness: {rule.get('reason') or 'blocked by shell_deny in routing.json'}."
        if override:
            reason += f" Prefix `{override}` to run it anyway."
        deny(reason)
        return 0

    return 0


if __name__ == "__main__":
    try:
        raise SystemExit(main())
    except Exception as exc:
        sys.stderr.write(f"agy-harness guard_shell error: {exc}\n")
        raise SystemExit(0)
