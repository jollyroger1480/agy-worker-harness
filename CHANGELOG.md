# Changelog

## 1.1.0 (2026-12-21): first public release

- Carbon leader with agy subagent tiers by job type: architect, code and security reviewers (read-only, every finding checked against the file), exec, fast coder, read and lookup. The hook pins `TypeName` and a tier alias agy accepts, and maps display names to tiers.
- `AGY-REASON:` override; hard-thinking jobs never land on read or lookup; chores are pointed at the free lane.
- Bundled `swarm` free-worker dispatcher (the same one claude-code-worker-harness ships): lanes, fallback, fan-out, batch, quota and failure cooldowns, process-group kill on timeout, refuses paid or disabled workers. Example workers you edit: an OpenAI-compatible endpoint, an agent-CLI template, and agy itself. Turn workers on or off with `"enabled"`, reorder lanes to choose who goes first.
- Shell guard: blocks self-matching `pgrep -f` waits, swarm calls that would run on the agy worker first (it shares the leader's Gemini pool; `swarm.block_self` or `AGY_SWARM_SELF=1` turns it off), and your own `shell_deny` list.
- Context hook: private notes at 150K and 200K; pairs with `AGY_CLI_AUTO_COMPACT_OVERRIDE=250K`; never asks you to compact.
- `install.sh`: symlink install of the plugin and swarm (or an existing `SWARM` path), `--no-swarm`, `--dry-run`, `--uninstall`.
