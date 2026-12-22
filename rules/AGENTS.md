---
trigger: always_on
---

# agy-harness routing

The main session is the leader on **Gemini Carbon (High)** (`gemini-4-carbon-high`): it plans, judges, integrates, does live or sensitive writes, and gives the final answer. Everything else goes to the cheapest worker that can do it.

All Gemini models (Carbon, Neon, Helium, Hydrogen) share one weekly pool with the leader (`agy usage`). So bounded jobs go to the **free lane first** when it is set up, agy subagents second.

## 1. Free lane: `swarm` (no agy quota)

`swarm` sends a job to the free workers in `~/.config/swarm/swarm.json`, in lane order, with fallback when one is down or out of quota.

- Repo work (code, tests, review of a diff): `swarm -k code -C <repo> --edit "<task>"` / `swarm -k review -C <repo> "<what to review>"`
- Text (ideas, drafts, research, summaries of text you paste): `swarm -k ideas "<prompt>"`
- Many jobs at once: `swarm --batch jobs.jsonl` (one `{"kind","prompt","dir","edit","worker"}` per line); same job to several workers: `--fanout N`
- Who is up: `swarm --probe`
- Do not send swarm jobs to the `agy` worker from here: it is your own pool. The shell hook refuses `-w agy` and lanes whose first available worker is agy (prefix `AGY_SWARM_SELF=1` to force).
- If swarm is not installed or every worker is down, do the job inline or with an agy subagent.
- Treat free-lane output as a draft: read the diff, run the tests, check facts against files.

## 2. agy subagents (`invoke_subagent`; the hook pins TypeName and Model)

`Model` takes `inherit | flash | pro | flash_lite` (plus `"Gemini Carbon (High)"` only for the two opt-in Carbon specialists with `AGY-REASON:`); the hook maps anything else.

| Role | TypeName | Model (tier) | Meant for (exact id, effort) |
|---|---|---|---|
| Complex architecture / optimization strategy (opt-in, read-only) | `agy-carbon-architect` | `Gemini Carbon (High)` | Carbon High (`gemini-4-carbon-high`, high; requires `AGY-REASON:`) |
| Complex multi-file engineering / optimization patches (opt-in, where Neon wasn't enough) | `agy-carbon-engineer` | `Gemini Carbon (High)` | Carbon High (`gemini-4-carbon-high`, high; requires `AGY-REASON:`) |
| Architecture, plan review | `agy-architect` | `pro` | Neon XHigh (`gemini-4-neon-xhigh`, xhigh) |
| Code / security review (read-only, verifies each finding) | `agy-code-reviewer` / `agy-security-reviewer` | `pro` | Neon High (`gemini-4-neon-high`, high) |
| Multi-file code, debugging, fixes with tests | `agy-exec` | `pro` | Neon Medium (`gemini-4-neon-medium`, medium) |
| Single-file / mechanical edits | `agy-fast-coder` | `flash` | Hydrogen Medium (`gemini-4-hydrogen-medium`, medium) |
| Read a doc/log/code and report | `agy-read` | `flash` | Hydrogen Low (`gemini-4-hydrogen-low`, low) |
| Status, grep, where-is | `agy-lookup` | `flash_lite` | Helium Low (`gemini-helium-low`, low), the cheapest tier |

- Vague spawns go to `agy-read`. Hard thinking (debug, root cause, investigate, race, deadlock) never lands on read/lookup.
- Opt-in Carbon specialists (`agy-carbon-architect`, `agy-carbon-engineer`) are never auto-routed and require `AGY-REASON: <why>` in `Prompt`; use only for complex architecture or difficult optimization patches.
- A read/lookup job asking for `pro` is refused unless the Prompt has `AGY-REASON: <why>`.

## 3. Native `/swarm` board

When the user asks for an agy swarm board, give each member the model for its role from the table above with `swarm{action:"add", name, brief, model}` (Helium Low for lookups, Hydrogen Low for readers, Neon Medium for coders, Neon High for the verifier; `swarm{action:"models"}` shows the exact names it takes). Hand repo-sized leaf jobs to the `swarm` command instead of adding a member when the free lane can do them.

## 4. Context

agy compacts by itself (`AGY_CLI_AUTO_COMPACT_OVERRIDE=250K`). Never ask the user to run `/compact` and never talk about context size; from 150K hand long reads to `agy-read` / `agy-lookup` / `swarm`.

## Hard rules

Never send keys, `.env` values, customer data or private documents to a free worker.

## One level only

Workers and sub-agents do their one job and report back to the leader. They never start more workers or sub-agents (`invoke_subagent`, `swarm`, `agy -p`, `claude -p` and the like); the hooks deny it inside a sub-agent and in swarm-launched agy jobs (`AGY_HARNESS_LEAF=1`). Stuck, or the job is bigger than the brief: stop and report what you found and what you need. Only the leader delegates.
