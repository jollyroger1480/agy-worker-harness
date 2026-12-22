#!/usr/bin/env python3
"""One level of delegation: agy sub-agents and swarm jobs do not start more workers."""

from __future__ import annotations

import json
import os
import subprocess
import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
HOOKS = ROOT / "hooks"
sys.path.insert(0, str(HOOKS))
from router_lib import LEAF_REASON, is_leaf, starts_worker  # noqa: E402

LEAF_VARS = ("AGY_HARNESS_LEAF", "SWARM_LEAF", "AGY_HARNESS_LEAF_WORKERS")


def run(hook: str, payload: dict, env: dict | None = None) -> dict:
    e = {k: v for k, v in os.environ.items() if k not in LEAF_VARS}
    e.update(env or {})
    out = subprocess.run([sys.executable, str(HOOKS / hook)], input=json.dumps(payload),
                         capture_output=True, text=True, env=e).stdout
    return json.loads(out) if out.strip() else {}


def shell(cmd: str, conv: str = "b", root: str = "a") -> dict:
    return {"conversationId": conv, "rootConversationId": root,
            "toolCall": {"name": "run_command", "args": {"CommandLine": cmd}}}


def spawn(conv: str = "b", root: str = "a") -> dict:
    return {"conversationId": conv, "rootConversationId": root,
            "toolCall": {"name": "invoke_subagent", "args": {"TypeName": "agy-read", "Prompt": "read x"}}}


class StartsWorkerTests(unittest.TestCase):
    def setUp(self) -> None:
        for var in LEAF_VARS:
            os.environ.pop(var, None)

    def test_worker_in_command_position(self) -> None:
        for cmd in (
            'cd x && swarm -k code "hi"',
            "nice -n 10 timeout 300 swarm -w agy hi",
            "timeout 5m swarm hi",
            'out=$(claude -p "hi")',
            'echo "result: $(agy -p hi)"',
            "FOO=1 ~/.local/bin/swarm --batch jobs.jsonl",
            "python3 ./swarm/swarm.py --probe",
            "agy -p hello",
            "gemini --prompt hello",
            "codex exec 'fix the test'",
            "bash -c 'swarm -k read x'",
            "(swarm hi)",
        ):
            self.assertTrue(starts_worker(cmd), cmd)

    def test_mentions_are_not_calls(self) -> None:
        for cmd in (
            "ls ~/.local/bin/swarm; grep swarm_hint f.py",
            'echo "run swarm later"',
            'grep -E "swarm|claude -p|agy" notes.md',
            "claude --version; agy --version",
            "git log --grep=swarm",
            "agy models",
            "echo 'out=$(claude -p hi)'",
        ):
            self.assertFalse(starts_worker(cmd), cmd)

    def test_extra_worker_names(self) -> None:
        os.environ["AGY_HARNESS_LEAF_WORKERS"] = "my-dispatch"
        try:
            self.assertTrue(starts_worker("my-dispatch do it"))
        finally:
            del os.environ["AGY_HARNESS_LEAF_WORKERS"]
        self.assertFalse(starts_worker("my-dispatch do it"))

    def test_is_leaf(self) -> None:
        self.assertTrue(is_leaf({"conversationId": "b", "rootConversationId": "a"}))
        self.assertFalse(is_leaf({"conversationId": "a", "rootConversationId": "a"}))
        self.assertFalse(is_leaf({}))
        os.environ["SWARM_LEAF"] = "1"
        try:
            self.assertTrue(is_leaf({}))
        finally:
            del os.environ["SWARM_LEAF"]


class HookTests(unittest.TestCase):
    def test_subagent_shell_dispatch_denied(self) -> None:
        out = run("guard_shell.py", shell("swarm -k code hi"))
        self.assertEqual(out, {"decision": "deny", "reason": LEAF_REASON})

    def test_subagent_harmless_shell_allowed(self) -> None:
        self.assertEqual(run("guard_shell.py", shell("ls ~/.local/bin/swarm")), {})
        self.assertEqual(run("guard_shell.py", shell("git status")), {})

    def test_leader_shell_untouched_by_leaf_rule(self) -> None:
        self.assertEqual(run("guard_shell.py", shell("echo hi", conv="a")), {})
        out = run("guard_shell.py", shell("claude -p hi", conv="a"))
        self.assertNotEqual(out.get("reason"), LEAF_REASON)

    def test_subagent_cannot_spawn_subagent(self) -> None:
        self.assertEqual(run("guard_subagent.py", spawn()), {"decision": "deny", "reason": LEAF_REASON})

    def test_leader_spawn_still_routed(self) -> None:
        self.assertNotEqual(run("guard_subagent.py", spawn(conv="a")).get("decision"), "deny")

    def test_swarm_launched_agy_is_leaf(self) -> None:
        for env in ({"AGY_HARNESS_LEAF": "1"}, {"SWARM_LEAF": "1"}):
            self.assertEqual(run("guard_subagent.py", spawn(conv="a"), env).get("decision"), "deny", env)
            self.assertEqual(run("guard_shell.py", shell("claude -p hi", conv="a"), env).get("decision"), "deny", env)


class DocsTests(unittest.TestCase):
    def test_every_agent_and_the_rules_say_one_level(self) -> None:
        for path in sorted((ROOT / "agents").glob("*.md")):
            self.assertIn("One level only", path.read_text(), path.name)
            self.assertIn("report back to the leader", path.read_text(), path.name)
        self.assertIn("## One level only", (ROOT / "rules" / "AGENTS.md").read_text())
        self.assertIn("One level only", (ROOT / "skills" / "agy-harness" / "SKILL.md").read_text())


if __name__ == "__main__":
    unittest.main()
