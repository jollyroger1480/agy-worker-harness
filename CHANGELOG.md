# Changelog

## 1.2.0 (2026-12-21): one level of delegation, Helium Low lookups, model check

- **One level only.** Workers and sub-agents do their one job and report back to the leader; they never start more workers or sub-agents. If they are stuck or the job is bigger than the brief, they stop and say what they found and what they need. Inside an agy sub-agent (`conversationId` differs from `rootConversationId`) or a swarm job (`AGY_HARNESS_LEAF=1` or `SWARM_LEAF=1`), `guard_subagent.py` denies `invoke_subagent` and `guard_shell.py` denies commands that start a worker (`swarm`, `agy -p`, `claude -p` and similar). Text that only mentions them is allowed. Extra names go in `AGY_HARNESS_LEAF_WORKERS`.
- **Agent files, rules and skill** state the rule.
- **swarm marks its workers.** Each worker gets `SWARM_DEPTH=1` and `SWARM_LEAF=1` (plus `AGY_HARNESS_LEAF=1` for `agy`), and `swarm` exits with code 3 when it is started inside a swarm job.
- **Lookup on Helium Low.** The lookup role's exact id is `gemini-helium-low` (Gemini Helium Low); its sub-agent tier stays `flash_lite`.
- **New: `bin/agy-check-models`.** Compares the exact ids in `routing.json` with `agy models` and reports stale ids and unused model families; it never edits anything. Families you skip on purpose go in `models_known_unused`.
- **Tests.** New `tests/test_leaf.py` and `tests/test_check_models.py`; the swarm tests cover the depth refusal and the worker marks; `run_all.sh` checks that the installed swarm refuses inside a job.

## 1.1.0 (2026-12-21): first public release

- Carbon leader with agy subagent tiers by job type: architect, code and security reviewers (read-only, every finding checked against the file), exec, fast coder, read and lookup. The hook pins `TypeName` and a tier alias agy accepts, and maps display names to tiers.
- `AGY-REASON:` override; hard-thinking jobs never land on read or lookup; chores are pointed at the free lane.
- Bundled `swarm` free-worker dispatcher (the same one claude-code-worker-harness ships): lanes, fallback, fan-out, batch, quota and failure cooldowns, process-group kill on timeout, refuses paid or disabled workers. Example workers you edit: an OpenAI-compatible endpoint, an agent-CLI template, and agy itself. Turn workers on or off with `"enabled"`, reorder lanes to choose who goes first.
- Shell guard: blocks self-matching `pgrep -f` waits, swarm calls that would run on the agy worker first (it shares the leader's Gemini pool; `swarm.block_self` or `AGY_SWARM_SELF=1` turns it off), and your own `shell_deny` list.
- Context hook: private notes at 150K and 200K; pairs with `AGY_CLI_AUTO_COMPACT_OVERRIDE=250K`; never asks you to compact.
- `install.sh`: symlink install of the plugin and swarm (or an existing `SWARM` path), `--no-swarm`, `--dry-run`, `--uninstall`.
