"""Shared routing and transcript utilities for agy-harness hooks.

Same lead-and-workers idea as claude-code-worker-harness:
  - Leader = Gemini Carbon (High), main session only.
  - AGY subagents by tier: agy-architect / agy-code-reviewer / agy-security-reviewer / agy-exec
    (pro), agy-fast-coder / agy-read (flash), agy-lookup (flash_lite).
  - Free lane = `swarm` from claude-code-worker-harness, if installed.

invoke_subagent `Model` only accepts inherit|flash|pro|flash_lite (agy rejects anything
else), so role_model() returns the row's `agent_tier`; exact model ids + effort in
routing.json are for `agy -p --model <id>` calls and the native swarm tool.
"""

from __future__ import annotations

import json
import os
import re
import shlex
from pathlib import Path

HERE = Path(__file__).resolve().parent


def routing_path() -> Path:
    override = os.environ.get("AGY_HARNESS_CONFIG")
    if override:
        return Path(override)
    return HERE / "routing.json"


# Priority order:
# 1. Architecture / system design (stays on agy-architect, never confused with code review)
# 2. Code / security review (read-only agy-code-reviewer / agy-security-reviewer)
# 3. Heavy execution (multi-file code, refactor, debug, root cause, tests)
# 4. Fast mechanical coding (boilerplate, single-file edit, rename, format)
# 5. Read / summarize (docs, logs, long files)
# 6. Lookup / scout (grep, find, status, where-is)
# 7. Free-lane odd chores (self-contained text/draft/table/regex/blurb)
ARCH_RE = re.compile(
    r"\b(architect(?:ure)?|system design|design decision|schema design|trade-?offs?|"
    r"system plan|technical plan|rfc|migration plan)\b",
    re.I,
)
REVIEW_RE = re.compile(
    r"\b(code review|security review|review (?:this|the|my) (?:code|diff|patch|pr|pull request|change)s?|"
    r"audit (?:this|the) (?:diff|patch|pr)|find bugs in)\b",
    re.I,
)
EXEC_RE = re.compile(
    r"\b(implement|multi-?file|refactor|patch|fix (?:the |this )?(?:bug|crash|failure|issue|error)|"
    r"write (?:the )?(?:code|feature|module|service|tests?)|port |migrate)\b",
    re.I,
)
FAST_CODE_RE = re.compile(
    r"\b(boilerplate|single-?file (?:fix|edit)|rename symbols?|format (?:code|files?)|"
    r"add type hints?|scaffold|stub out|mechanical (?:edit|change|transform))\b",
    re.I,
)
READ_RE = re.compile(
    r"\b(read|summari[sz]e|summary|document(?:ation)?|docs|markdown|\.md\b|pdf|pages?|digest|transcript)\b",
    re.I,
)
LOOKUP_RE = re.compile(
    r"\b(status|grep|rg\b|find|where is|list files|look ?up|search the|locate|inventory)\b",
    re.I,
)
FREE_CHORE_RE = re.compile(
    r"\b(rewrite (?:this |the )?(?:paragraph|blurb|copy)|plain english|suggest names?|"
    r"turn (?:this |a )?table into csv|draft (?:an? )?image prompt|first-?pass regex|"
    r"brainstorm (?:titles?|names?|ideas?)|classify (?:these|this) list)\b",
    re.I,
)
# Hard-thinking guard: never let hard reasoning land on lookup, read, or fast_code.
HARD_RE = re.compile(
    r"\b(solve|from scratch|prove|derive|debug|root cause|investigate|security audit|"
    r"analy[sz]e deeply|second opinion|independent(?:ly)? verify|reason (?:about|through)|"
    r"cryptanaly\w*|race condition|deadlock|memory leak)\b",
    re.I,
)

HEAD_CHARS = 450


def load_routing(path: Path | None = None) -> dict:
    p = path or routing_path()
    with p.open("r", encoding="utf-8") as fh:
        return json.load(fh)


def workers(routing: dict) -> list[dict]:
    return list(routing.get("agy_workers") or [])


def worker_row(role: str, routing: dict) -> dict | None:
    for row in workers(routing):
        if row.get("role") == role:
            return row
    return None


def role_for_subagent_type(subagent_type: str, routing: dict) -> str:
    st = (subagent_type or "").strip()
    if not st:
        return ""
    for row in workers(routing):
        if st in (row.get("subagent_types") or []):
            return str(row.get("role") or "")
    return ""


def canonical_worker_type(role: str, text: str = "", requested_type: str = "") -> str:
    req = (requested_type or "").strip()
    if req in {
        "agy-architect",
        "agy-exec",
        "agy-fast-coder",
        "agy-read",
        "agy-lookup",
        "agy-code-reviewer",
        "agy-security-reviewer",
    }:
        return req
    if role == "architect":
        return "agy-architect"
    if role == "execution":
        return "agy-exec"
    if role == "fast_code":
        return "agy-fast-coder"
    if role == "read":
        return "agy-read"
    if role == "lookup":
        return "agy-lookup"
    if role == "review":
        return "agy-security-reviewer" if "security" in (text or "").lower() else "agy-code-reviewer"
    return ""


def role_model(role: str, routing: dict) -> str:
    """The invoke_subagent `Model` value for a role: a tier alias, never a display name."""
    row = worker_row(role, routing) or {}
    tier = str(row.get("agent_tier") or "")
    allowed = set(routing.get("subagent_model_values") or ("inherit", "flash", "pro", "flash_lite"))
    return tier if tier in allowed else ""


def normalize_model(model: str, routing: dict) -> str:
    """Map a requested Model to a value agy accepts (inherit|flash|pro|flash_lite).

    agy refuses display names or ids ("Gemini Neon (High)", "gemini-4-carbon-high") on
    invoke_subagent; a refused call costs a resend, so map them to their tier instead.
    """
    m = (model or "").strip()
    allowed = set(routing.get("subagent_model_values") or ("inherit", "flash", "pro", "flash_lite"))
    if not m or m in allowed:
        return m
    low = m.lower()
    if "lite" in low:
        return "flash_lite"
    if any(k in low for k in ("flash", "hydrogen", "helium")):
        return "flash"
    if any(k in low for k in ("neon", "carbon", "pro", "orchestrator")):
        return "pro"
    return "inherit"


def role_label(role: str, routing: dict) -> str:
    """Human label for messages: exact model + effort the role is meant to run at."""
    row = worker_row(role, routing) or {}
    model, effort = row.get("model") or "", row.get("effort") or ""
    return f"{model}, effort {effort}" if model and effort else str(model or row.get("agent_tier") or "")


def swarm_hint(role: str) -> str:
    """Free-lane command to try first for a role (workers other than agy never spend the agy pool)."""
    if role in ("execution", "fast_code"):
        return 'swarm -k code -C <repo> --edit "<task>"'
    if role in ("read", "lookup"):
        return 'swarm -k read "<task>"'
    return 'swarm "<task>"'


def is_passthrough(subagent_type: str, routing: dict) -> bool:
    return (subagent_type or "").strip() in set(routing.get("passthrough_types") or [])


def is_expensive(model: str, routing: dict) -> bool:
    folded = (model or "").lower()
    if not folded or folded in {"inherit", "flash", "flash_lite"}:
        return False
    return any(marker in folded for marker in (routing.get("expensive_markers") or []))


def has_reason(text: str, routing: dict) -> bool:
    token = str(routing.get("reason_token") or "AGY-REASON:")
    return token in (text or "")


def task_head(args: dict) -> str:
    """Role + opening of Prompt where the actual job is stated."""
    parts = []
    for key in ("Role", "role", "TypeName", "type_name"):
        val = args.get(key)
        if isinstance(val, str) and val.strip():
            parts.append(val.strip())
    prompt = args.get("Prompt") or args.get("prompt") or ""
    if isinstance(prompt, str) and prompt.strip():
        parts.append(prompt[:HEAD_CHARS])
    return "\n".join(parts)


def task_text(args: dict) -> str:
    parts = []
    for key in ("Role", "role", "TypeName", "type_name", "Prompt", "prompt"):
        val = args.get(key)
        if isinstance(val, str) and val.strip():
            parts.append(val.strip())
    return "\n".join(parts)


def keyword_role(blob: str) -> str | None:
    if not blob:
        return None
    if ARCH_RE.search(blob):
        return "architect"
    if REVIEW_RE.search(blob):
        return "review"
    if EXEC_RE.search(blob):
        return "execution"
    if FAST_CODE_RE.search(blob):
        return "fast_code"
    if FREE_CHORE_RE.search(blob):
        return "free_lane"
    if READ_RE.search(blob):
        return "read"
    if LOOKUP_RE.search(blob):
        return "lookup"
    return None


def classify(text: str, subagent_type: str, routing: dict, head: str = "") -> str | None:
    # Explicit named worker type takes precedence (except generic "self" or "research" which can be refined).
    st = (subagent_type or "").strip()
    if st and st not in {"self", "research"}:
        explicit = role_for_subagent_type(st, routing)
        if explicit:
            return explicit

    blob = text or ""
    role = keyword_role(head) if head else None
    if role is None:
        role = keyword_role(blob)

    # Built-in `research` stays on read/lookup unless hard-thinking words appear.
    if st == "research" and role is None:
        role = "read"

    # Hard-thinking work must NEVER be sent to lookup, read, fast_code, or free_lane.
    if role in (None, "read", "lookup", "fast_code", "free_lane") and HARD_RE.search(blob):
        return "execution"

    return role


def estimate_agy_tokens(transcript_path: str) -> int | None:
    """Read live context tokens from Antigravity's transcript.jsonl.

    Antigravity writes PLANNER_RESPONSE records with top-level `input_tokens`
    and `cache_read_tokens`. Also supports nested `message.usage` as fallback,
    and bytes // 4 for small transcripts (< 2 MB) without token metadata.
    """
    if not transcript_path:
        return None
    path = Path(transcript_path)
    if not path.is_file():
        return None
    try:
        size = path.stat().st_size
        with path.open("rb") as fh:
            fh.seek(max(0, size - 2_000_000))
            tail = fh.read().decode("utf-8", "replace")
    except OSError:
        return None

    for line in reversed(tail.splitlines()):
        if "input_tokens" not in line and '"usage"' not in line:
            continue
        try:
            rec = json.loads(line)
        except ValueError:
            continue
        if not isinstance(rec, dict):
            continue
        # Native Antigravity transcript format:
        # {"type":"PLANNER_RESPONSE","input_tokens":31239,"cache_read_tokens":0,...}
        if "input_tokens" in rec:
            total = int(rec.get("input_tokens") or 0) + int(rec.get("cache_read_tokens") or 0)
            if total > 0:
                return total
        # Fallback nested usage format:
        usage = (rec.get("message") or {}).get("usage") if isinstance(rec.get("message"), dict) else None
        if isinstance(usage, dict):
            total = sum(
                int(usage.get(k) or 0)
                for k in ("input_tokens", "cache_read_input_tokens", "cache_creation_input_tokens")
            )
            if total > 0:
                return total

    return size // 4 if size <= 2_000_000 else None


# --- One level only: workers do the job and report back to the leader. ---
LEAF_REASON = (
    "agy-harness: one level only. A worker or sub-agent does not start more workers or sub-agents "
    "(invoke_subagent, swarm, agy -p, claude -p and the like). Do the job yourself, or stop and "
    "report back to the leader what you found and what you need."
)


def is_leaf(payload: dict) -> bool:
    """True inside an agy sub-agent (conversationId != rootConversationId) or a swarm-launched job."""
    if os.environ.get("AGY_HARNESS_LEAF") == "1" or os.environ.get("SWARM_LEAF") == "1":
        return True
    conv, root = payload.get("conversationId"), payload.get("rootConversationId")
    return bool(conv and root and conv != root)


LEAF_WORKERS = {"swarm", "swarm-openai-chat", "grok-leaf"}
# A CLI that is a worker only in its one-shot form.
ONE_SHOT = {
    "claude": {"-p", "--print"},
    "agy": {"-p", "--print"},
    "gemini": {"-p", "--prompt"},
    "grok": {"-p", "--prompt"},
    "codex": {"exec"},
}
WRAPPERS = {"nice", "ionice", "timeout", "env", "sudo", "nohup", "setsid", "exec", "command",
            "time", "stdbuf", "xargs", "chrt", "taskset"}
SHELLS = {"sh", "bash", "zsh", "dash"}
_ASSIGN = re.compile(r"^[A-Za-z_][A-Za-z0-9_]*=")
_WRAPPER_ARG = re.compile(r"^(-.*|\d+(\.\d+)?[smhd]?)$")


def leaf_worker_names() -> set[str]:
    """Built-in worker commands plus any in AGY_HARNESS_LEAF_WORKERS (comma-separated)."""
    extra = os.environ.get("AGY_HARNESS_LEAF_WORKERS", "")
    return LEAF_WORKERS | {n.strip() for n in extra.split(",") if n.strip()}


def shell_segments(cmd: str) -> list[str]:
    """Split a shell line into simple commands, respecting quotes.

    Separators: ; & | newline ( ) { } and the start of $( or a backtick. Inside double
    quotes only $( and backticks split (they still run); single quotes never split.
    """
    out: list[str] = []
    cur: list[str] = []
    quote = ""
    i, n = 0, len(cmd)
    while i < n:
        c = cmd[i]
        if quote == "'":
            cur.append(c)
            if c == "'":
                quote = ""
        elif c == "\\" and i + 1 < n:
            cur.append(cmd[i:i + 2])
            i += 2
            continue
        elif quote == '"':
            if c == '"':
                quote = ""
                cur.append(c)
            elif c == "`" or cmd.startswith("$(", i):
                out.append("".join(cur))
                cur = []
                i += 2 if c == "$" else 1
                continue
            else:
                cur.append(c)
        elif c in "'\"":
            quote = c
            cur.append(c)
        elif cmd.startswith("$(", i):
            out.append("".join(cur))
            cur = []
            i += 2
            continue
        elif c in ";&|\n(){}`":
            out.append("".join(cur))
            cur = []
        else:
            cur.append(c)
        i += 1
    out.append("".join(cur))
    return [s for s in out if s.strip()]


def starts_worker(cmd: str, _depth: int = 0) -> bool:
    """True when any simple command in `cmd` runs a worker (command position only)."""
    workers = leaf_worker_names()
    for seg in shell_segments(cmd):
        try:
            toks = shlex.split(seg, comments=True)
        except ValueError:
            toks = seg.split()
        i = 0
        while i < len(toks):
            if _ASSIGN.match(toks[i]):
                i += 1
                continue
            if toks[i].rsplit("/", 1)[-1] in WRAPPERS:
                i += 1
                while i < len(toks) and (_WRAPPER_ARG.match(toks[i]) or _ASSIGN.match(toks[i])):
                    i += 1
                continue
            break
        if i >= len(toks):
            continue
        base = toks[i].rsplit("/", 1)[-1]
        args = toks[i + 1:]
        if base in workers:
            return True
        if base in ONE_SHOT and any(a in ONE_SHOT[base] for a in args):
            return True
        if re.match(r"^python[0-9.]*$", base):
            rest = [a for a in args if not a.startswith("-")]
            if rest and rest[0].rsplit("/", 1)[-1] in workers | {"swarm.py"}:
                return True
        if base in SHELLS and "-c" in args and _depth < 3:
            k = args.index("-c")
            if k + 1 < len(args) and starts_worker(args[k + 1], _depth + 1):
                return True
    return False
