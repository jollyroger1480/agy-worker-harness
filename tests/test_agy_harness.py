#!/usr/bin/env python3
"""Tests for agy-harness routing and hooks.

No live model calls: swarm is replaced by a fake module in a temp dir.
"""

from __future__ import annotations

import json
import os
import re
import subprocess
import sys
import tempfile
import textwrap
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
HOOKS = ROOT / "hooks"
ROUTING = json.loads((HOOKS / "routing.json").read_text(encoding="utf-8"))
TIERS = {"inherit", "flash", "pro", "flash_lite"}
SUBAGENT_MODEL_VALUES = TIERS | {"Gemini Carbon (High)"}

sys.path.insert(0, str(HOOKS))
import router_lib  # noqa: E402

FAKE_SWARM_PY = textwrap.dedent(
    """
    import re
    def load():
        return {"workers": {"coder": {"argv_edit": ["x"]}, "agy": {"argv_edit": ["x"]}, "texter": {},
                            "off": {"argv_edit": ["x"]}},
                "lanes": {"code": ["off", "coder", "agy"], "review": ["agy", "coder", "texter"],
                          "research": ["agy", "texter"], "read": ["texter", "coder"],
                          "ideas": ["texter", "agy"], "edit": ["texter", "agy"]}}
    def available(name, cfg):
        return (name != "off", "ok")
    def guess_kind(prompt):
        if re.search(r"\\breview\\b", prompt): return "review"
        if re.search(r"\\bfix\\b", prompt): return "code"
        return "ideas"
    """
)


def run_hook(script: str, payload: dict, env_extra: dict | None = None) -> tuple[int, dict | None, str]:
    env = os.environ.copy()
    if env_extra:
        env.update(env_extra)
    proc = subprocess.run(
        [sys.executable, str(HOOKS / script)],
        input=json.dumps(payload),
        text=True,
        capture_output=True,
        env=env,
    )
    out = proc.stdout.strip()
    parsed = json.loads(out) if out else None
    return proc.returncode, parsed, proc.stderr


def frontmatter(path: Path) -> dict:
    text = path.read_text(encoding="utf-8")
    m = re.match(r"^---\n(.*?)\n---\n", text, re.S)
    assert m, f"{path} has no frontmatter"
    out: dict = {}
    key = None
    for line in m.group(1).splitlines():
        if line.startswith("  - ") and key:
            out.setdefault(key, []).append(line[4:].strip())
        elif ":" in line:
            key, val = line.split(":", 1)
            key = key.strip()
            val = val.strip().strip('"')
            out[key] = val if val else []
    return out


class TestRoutingTable(unittest.TestCase):
    def row(self, role):
        return router_lib.worker_row(role, ROUTING)

    def test_leader_is_carbon_high(self):
        lead = self.row("commander")
        self.assertEqual(lead["model_id"], "gemini-4-carbon-high")
        self.assertEqual(lead["effort"], "high")

    def test_effort_per_tier(self):
        want = {"lookup": "low", "read": "low", "fast_code": "medium", "execution": "medium",
                "review": "high", "architect": "xhigh"}
        for role, effort in want.items():
            self.assertEqual(self.row(role)["effort"], effort, role)

    def test_tiers_are_values_agy_accepts(self):
        for row in ROUTING["agy_workers"]:
            if row.get("agent_tier"):
                self.assertIn(row["agent_tier"], SUBAGENT_MODEL_VALUES, row["role"])
                self.assertEqual(router_lib.role_model(row["role"], ROUTING), row["agent_tier"])

    def test_cheapest_tier_for_lookup_and_strong_for_architect(self):
        self.assertEqual(self.row("lookup")["agent_tier"], "flash_lite")
        self.assertEqual(self.row("read")["agent_tier"], "flash")
        self.assertEqual(self.row("architect")["agent_tier"], "pro")
        self.assertNotIn("carbon", self.row("architect")["model_id"])  # off the leader's model

    def test_model_ids_look_like_agy_slugs(self):
        for row in ROUTING["agy_workers"]:
            mid = row.get("model_id")
            if mid:
                self.assertRegex(mid, r"^gemini-(4-)?(carbon|neon|hydrogen|helium)-(low|medium|high|xhigh)$")

    def test_context_steps_match_the_claude_harness(self):
        self.assertEqual(ROUTING["context_delegate_tokens"], 150000)
        self.assertEqual(ROUTING["context_warn_tokens"], 200000)
        self.assertEqual(ROUTING["context_limit_tokens"], 250000)
        self.assertIn("250K", ROUTING["auto_compact_env"])

    def test_self_pool_guard_is_on_by_default(self):
        self.assertIs(ROUTING["swarm"]["block_self"], True)
        self.assertEqual(ROUTING["swarm"]["self_worker"], "agy")

    def test_bundled_swarm_puts_agy_last(self):
        cfg = json.loads((ROOT / "swarm" / "swarm.json").read_text())
        for lane, names in cfg["lanes"].items():
            if "agy" in names:
                self.assertEqual(names[-1], "agy", lane)

    def test_normalize_model(self):
        n = lambda m: router_lib.normalize_model(m, ROUTING)  # noqa: E731
        self.assertEqual(n("Gemini Neon (XHigh)"), "pro")
        self.assertEqual(n("Gemini Carbon (High)"), "Gemini Carbon (High)")
        self.assertEqual(n("gemini-4-carbon-high"), "pro")
        self.assertEqual(n("gemini-4-hydrogen-low"), "flash")
        self.assertEqual(n("flash_lite"), "flash_lite")
        self.assertEqual(n("claude-opus-5-5-high"), "inherit")
        self.assertEqual(n(""), "")


class TestAgentFiles(unittest.TestCase):
    def test_each_agent_tier_matches_routing(self):
        seen = set()
        for row in ROUTING["agy_workers"]:
            for t in row.get("subagent_types") or []:
                path = ROOT / "agents" / f"{t}.md"
                if not path.is_file():
                    continue
                seen.add(t)
                fm = frontmatter(path)
                self.assertEqual(fm["model"], row["agent_tier"], t)
                self.assertEqual(fm["name"], t)
        self.assertEqual(len(seen), 9)

    def test_only_known_tools(self):
        known = {"read_file", "edit_file", "write_file", "run_command", "manage_task", "send_message", "search_web"}
        for path in (ROOT / "agents").glob("*.md"):
            tools = set(frontmatter(path).get("tools") or [])
            self.assertTrue(tools <= known, f"{path.name}: {tools - known}")

    def test_reviewers_are_read_only(self):
        for name in ("agy-code-reviewer", "agy-security-reviewer", "agy-architect",
                     "agy-carbon-architect", "agy-read", "agy-lookup"):
            tools = set(frontmatter(ROOT / "agents" / f"{name}.md").get("tools") or [])
            self.assertFalse(tools & {"edit_file", "write_file"}, name)
        body = (ROOT / "agents" / "agy-code-reviewer.md").read_text()
        self.assertIn("check it against the file", body)

    def test_no_retired_routes_in_text(self):
        files = [*ROOT.glob("agents/*.md"), *ROOT.glob("skills/*/SKILL.md"), ROOT / "rules" / "AGENTS.md",
                 HOOKS / "guard_subagent.py", HOOKS / "session_banner.py", HOOKS / "context_budget.py",
                 HOOKS / "routing.json"]
        for path in files:
            text = path.read_text(encoding="utf-8")
            self.assertNotIn("ocr-checked", text, path)
            self.assertNotIn("ocr review", text, path)
            self.assertNotRegex(text, r"(?i)(please|recommend\w*|should)\s+(run\s+)?`?/compact", str(path))


class TestSubagentGuard(unittest.TestCase):
    def _call(self, type_name: str, prompt: str, role: str = "", model: str = ""):
        args = {"TypeName": type_name, "Prompt": prompt}
        if role:
            args["Role"] = role
        if model:
            args["Model"] = model
        return run_hook("guard_subagent.py", {"toolCall": {"name": "invoke_subagent", "args": args}})

    def assertRouted(self, out, type_name, model):
        self.assertEqual(out["decision"], "allow")
        self.assertEqual(out["overwrite"].get("TypeName", type_name), type_name)
        self.assertEqual(out["overwrite"]["Model"], model)

    def test_architect(self):
        _, out, _ = self._call("self", "Design the system architecture and schema trade-offs for auth.")
        self.assertRouted(out, "agy-architect", "pro")

    def test_exec(self):
        _, out, _ = self._call("self", "Implement multi-file retry logic and fix the bug in worker.py")
        self.assertRouted(out, "agy-exec", "pro")
        self.assertIn("swarm -k code", out["reason"])

    def test_fast_coder(self):
        _, out, _ = self._call("self", "Add type hints and boilerplate unit tests for single-file edit.")
        self.assertRouted(out, "agy-fast-coder", "flash")

    def test_read(self):
        _, out, _ = self._call("self", "Summarize this 400-line markdown documentation file.")
        self.assertRouted(out, "agy-read", "flash")

    def test_lookup(self):
        _, out, _ = self._call("self", "Find where is the config loader and grep for timeout.")
        self.assertRouted(out, "agy-lookup", "flash_lite")

    def test_vague_spawn_goes_to_read(self):
        _, out, _ = self._call("self", "Help with the thing we discussed.")
        self.assertRouted(out, "agy-read", "flash")

    def test_hard_thinking_never_goes_to_read(self):
        _, out, _ = self._call("self", "Read the logs and investigate root cause of the deadlock.")
        self.assertRouted(out, "agy-exec", "pro")

    def test_code_review_goes_to_reviewer(self):
        _, out, _ = self._call("self", "Please do a code review of this pull request diff.")
        self.assertRouted(out, "agy-code-reviewer", "pro")
        self.assertNotIn("ocr", out["reason"])

    def test_review_of_patch_is_review_not_exec(self):
        _, out, _ = self._call("self", "Review this patch to the retry module.")
        self.assertRouted(out, "agy-code-reviewer", "pro")

    def test_security_review_goes_to_security_reviewer(self):
        _, out, _ = self._call("self", "Security review of the upload handler diff.")
        self.assertRouted(out, "agy-security-reviewer", "pro")

    def test_named_reviewer_type_is_allowed(self):
        _, out, _ = self._call("code-reviewer", "Look at hooks/router_lib.py changes.")
        self.assertRouted(out, "agy-code-reviewer", "pro")

    def test_free_chore_points_to_swarm(self):
        _, out, _ = self._call("self", "Rewrite this paragraph in plain English under 50 words.")
        self.assertEqual(out["decision"], "deny")
        self.assertIn("swarm", out["reason"])

    def test_display_name_model_never_reaches_agy(self):
        _, out, _ = self._call("agy-exec", "Implement the fix", model="Gemini Carbon (High)")
        self.assertIn(out["overwrite"]["Model"], TIERS)

    def test_reason_keeps_pick_but_fixes_value(self):
        _, out, _ = self._call("self", "AGY-REASON: needs deep model. Implement the fix",
                               model="Gemini Neon (XHigh)")
        self.assertEqual(out["overwrite"]["Model"], "pro")

    def test_expensive_model_on_lookup_blocked_then_allowed_with_reason(self):
        _, out, _ = self._call("self", "Find where is foo.py", model="pro")
        self.assertEqual(out["decision"], "deny")
        self.assertIn("flash_lite", out["reason"])
        _, out2, _ = self._call("self", "AGY-REASON: binary symbols. Find where is foo.py", model="pro")
        self.assertIsNone(out2)

    def test_passthrough(self):
        _, out, _ = self._call("image-generator", "Generate a clean studio photo")
        self.assertIsNone(out)

    def test_other_tools_ignored(self):
        _, out, _ = run_hook("guard_subagent.py", {"toolCall": {"name": "run_command", "args": {}}})
        self.assertIsNone(out)

    def test_carbon_specialists_denied_without_reason(self):
        for agent, expected_alt in (
            ("agy-carbon-architect", "agy-architect"),
            ("agy-carbon-engineer", "agy-exec"),
        ):
            for model in ("", "pro", "Gemini Carbon (High)"):
                _, out, _ = self._call(agent, "Optimize the system architecture and hot path.", model=model)
                self.assertEqual(out["decision"], "deny", (agent, model))
                self.assertIn("AGY-REASON:", out["reason"])
                self.assertIn(expected_alt, out["reason"])
                self.assertIn("swarm -k code", out["reason"])

    def test_carbon_specialists_allowed_with_reason_and_pinned(self):
        for agent in ("agy-carbon-architect", "agy-carbon-engineer"):
            for model in ("", "pro", "flash", "Gemini Carbon (High)"):
                _, out, _ = self._call(
                    agent,
                    "AGY-REASON: difficult optimization patch where Neon High plateaued. Optimize hot loop.",
                    model=model,
                )
                self.assertRouted(out, agent, "Gemini Carbon (High)")

    def test_normal_prompts_never_auto_escalate_to_carbon(self):
        _, arch_out, _ = self._call(
            "self",
            "Design the hardest multi-node system architecture and schema trade-offs for optimization.",
        )
        self.assertRouted(arch_out, "agy-architect", "pro")

        _, exec_out, _ = self._call(
            "self",
            "Implement multi-file optimization patch and root cause fix for memory leak.",
        )
        self.assertRouted(exec_out, "agy-exec", "pro")


class TestShellGuard(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.tmp = tempfile.TemporaryDirectory()
        cls.fake = Path(cls.tmp.name) / "swarm.py"
        cls.fake.write_text(FAKE_SWARM_PY)

    @classmethod
    def tearDownClass(cls):
        cls.tmp.cleanup()

    def _cmd(self, cmd: str):
        return run_hook(
            "guard_shell.py",
            {"toolCall": {"name": "run_command", "args": {"CommandLine": cmd}}},
            {"AGY_SWARM_PY": str(self.fake)},
        )

    def denied(self, cmd):
        _, out, _ = self._cmd(cmd)
        return out is not None and out["decision"] == "deny"

    def test_self_matching_wait(self):
        self.assertTrue(self.denied('until ! pgrep -f "myjob.py"; do sleep 2; done'))
        self.assertFalse(self.denied('until ! pgrep -f "[m]yjob.py"; do sleep 2; done'))

    def test_swarm_self_pool(self):
        self.assertTrue(self.denied('swarm -w agy "x"'))
        self.assertTrue(self.denied('swarm -k review "check it"'))
        self.assertTrue(self.denied('swarm "please review the diff"'))  # guessed review -> agy first
        self.assertFalse(self.denied('swarm -w coder -k review -C /tmp "check"'))
        self.assertFalse(self.denied('swarm -k code -C /tmp --edit "fix x"'))  # "off" skipped, coder first
        self.assertTrue(self.denied('swarm -k edit -C /tmp --edit "x"'))  # texter cannot edit -> agy
        self.assertFalse(self.denied('swarm "brainstorm names"'))  # ideas -> texter first
        self.assertFalse(self.denied("swarm --probe"))
        self.assertFalse(self.denied('AGY_SWARM_SELF=1 swarm -w agy "x"'))

    def test_self_pool_check_never_probes_remote_hosts(self):
        """The real swarm: a remote worker first in the lane is taken as up without an ssh probe
        (a 5 s hook must not wait on ssh), so a remote worker ahead of agy lets the call through."""
        with tempfile.TemporaryDirectory() as tmp:
            cfg = {"workers": {
                "r": {"host": "worker1", "bin": "x", "cost": "plan", "allowed": True, "argv_read": ["x"]},
                "agy": {"bin": sys.executable, "cost": "plan", "allowed": True, "argv_read": ["agy"]}},
                "lanes": {"review": ["r", "agy"], "ideas": ["agy"]}}
            path = Path(tmp) / "swarm.json"
            path.write_text(json.dumps(cfg))
            env = {"AGY_SWARM_PY": str(ROOT / "swarm" / "swarm.py"), "SWARM_CONFIG": str(path),
                   "SWARM_SSH": "/nonexistent/ssh-must-not-run", "SWARM_CACHE": str(Path(tmp) / "c")}
            call = lambda c: run_hook("guard_shell.py", {"toolCall": {"name": "run_command",  # noqa: E731
                                                                      "args": {"CommandLine": c}}}, env)[1]
            self.assertIsNone(call('swarm -k review "check it"'))
            self.assertEqual(call('swarm -k ideas "names"')["decision"], "deny")

    def test_self_pool_guard_can_be_turned_off(self):
        _, out, _ = run_hook("guard_shell.py",
                             {"toolCall": {"name": "run_command", "args": {"CommandLine": 'swarm -w agy "x"'}}},
                             {"AGY_SWARM_PY": str(self.fake), "AGY_SWARM_SELF": "1"})
        self.assertIsNone(out)
        with tempfile.TemporaryDirectory() as tmp:
            cfg = dict(ROUTING, swarm=dict(ROUTING["swarm"], block_self=False))
            path = Path(tmp) / "routing.json"
            path.write_text(json.dumps(cfg))
            _, out, _ = run_hook("guard_shell.py",
                                 {"toolCall": {"name": "run_command", "args": {"CommandLine": 'swarm -w agy "x"'}}},
                                 {"AGY_SWARM_PY": str(self.fake), "AGY_HARNESS_CONFIG": str(path)})
            self.assertIsNone(out)

    def test_user_deny_list(self):
        with tempfile.TemporaryDirectory() as tmp:
            cfg = dict(ROUTING, shell_deny=[{"pattern": r"\bpaid-cli\b", "reason": "paid route",
                                             "override": "ALLOW_PAID=1"}])
            path = Path(tmp) / "routing.json"
            path.write_text(json.dumps(cfg))
            env = {"AGY_SWARM_PY": str(self.fake), "AGY_HARNESS_CONFIG": str(path)}
            call = lambda c: run_hook("guard_shell.py", {"toolCall": {"name": "run_command",  # noqa: E731
                                                                      "args": {"CommandLine": c}}}, env)[1]
            out = call("paid-cli ask hi")
            self.assertEqual(out["decision"], "deny")
            self.assertIn("paid route", out["reason"])
            self.assertIsNone(call("ALLOW_PAID=1 paid-cli ask hi"))
            self.assertIsNone(call("ls -la"))
        self.assertEqual(ROUTING["shell_deny"], [])  # empty by default

    def test_plain_commands_pass(self):
        self.assertFalse(self.denied("ls -la"))


class TestContextBudgetAndBanner(unittest.TestCase):
    def test_steps_fire_once_and_never_ask_to_compact(self):
        with tempfile.TemporaryDirectory() as tmp:
            tpath = Path(tmp) / "transcript.jsonl"
            env = {"AGY_HARNESS_STATE_DIR": str(Path(tmp) / "state")}

            def at(n: int, inv: int = 0):
                tpath.write_text(json.dumps({"type": "PLANNER_RESPONSE", "input_tokens": n,
                                             "cache_read_tokens": 0}) + "\n")
                _, out, _ = run_hook("context_budget.py", {"conversationId": "c1", "invocationNum": inv,
                                                          "transcriptPath": str(tpath)}, env)
                return out["injectSteps"][0]["systemMessage"]["systemMessage"] if out else None

            self.assertIsNone(at(100000))
            msg1 = at(160000)
            self.assertIn("160,000", msg1)
            self.assertIn("swarm", msg1)
            self.assertIsNone(at(170000))  # same step: quiet
            self.assertIsNone(at(210000, inv=2))  # mid-turn: quiet
            msg2 = at(210000)
            self.assertIn("runs by itself", msg2)
            for msg in (msg1, msg2):
                self.assertNotRegex(msg, r"(?i)run /compact|/compact now|please compact")

    def test_session_banner(self):
        _, out, _ = run_hook("session_banner.py", {"conversationId": "c1"})
        msg = out["injectSteps"][0]["systemMessage"]["systemMessage"]
        self.assertIn("Carbon", msg)
        self.assertIn("agy-code-reviewer", msg)
        self.assertIn("AGY-REASON:", msg)


if __name__ == "__main__":
    unittest.main(verbosity=2)
