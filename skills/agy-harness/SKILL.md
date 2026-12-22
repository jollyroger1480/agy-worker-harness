---
name: agy-harness
description: "Which worker gets a job in Antigravity: Carbon leader, agy subagent tiers (architect, reviewers, exec, fast-coder, read, lookup) and the free lane (swarm). Use when spawning subagents, building a swarm or deciding who does a job."
---

# agy-harness: who does the job

| Job | Worker | Cost |
|---|---|---|
| Plan, judge, integrate, live writes, final answer | leader (Gemini Carbon High) | Gemini pool |
| Leaf repo code, tests, diff review | `swarm -k code\|review -C <repo>` | free workers |
| Text: ideas, drafts, research, summaries | `swarm -k ideas\|research\|read "..."` | free workers |
| Architecture, plan review | `agy-architect` (pro; Neon XHigh) | Gemini pool |
| Code / security review, read-only, verified findings | `agy-code-reviewer` / `agy-security-reviewer` (pro; Neon High) | Gemini pool |
| Multi-file code, debugging, fixes with tests | `agy-exec` (pro; Neon Medium) | Gemini pool |
| Single-file / mechanical edits | `agy-fast-coder` (flash; Hydrogen Medium) | Gemini pool |
| Read a doc/log/code and report | `agy-read` (flash; Hydrogen Low) | Gemini pool |
| Status, grep, where-is | `agy-lookup` (flash_lite; Helium Low, cheapest) | Gemini pool |

The `invoke_subagent` hook pins `TypeName` and `Model` (only `inherit|flash|pro|flash_lite` are accepted). Put `AGY-REASON: <why>` in the Prompt to override. Exact model ids and efforts per role are in `hooks/routing.json`.

Big jobs: split into independent pieces, send the leaf pieces to `swarm --batch` and the judgment pieces to agy subagents, then have `agy-code-reviewer` check the merged result before you call it done.

One level only: only the leader delegates. Sub-agents and swarm workers do their one job and report back; the hooks deny them `invoke_subagent` and worker commands (`swarm`, `agy -p`, `claude -p`).

Shell guard (`guard_shell.py`) refuses self-matching `pgrep -f` waits, swarm calls that would run the agy worker first (your own pool; `swarm.block_self` in routing.json), and anything in your `shell_deny` list.

Context: agy compacts by itself; the budget hook only says "delegate" at 150K and "compaction close" at 200K, privately.
