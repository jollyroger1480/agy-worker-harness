# Changelog

## 1.4.0 (2026-12-23): cleaner patches from remote jobs, resume, key redaction, job journal

- **Remote patches hold source only.** The change from a remote edit job no longer brings back build output or tool state. Ignored files, build dirs, nested repos, new binaries and files over 1 MB are left out and listed in `patch_skipped`. The new `patch` block in the swarm config sets the rules. File bytes, including CRLF line endings, survive the trip.
- **A patch that does not apply is now a failure.** The status is `patch-failed` and swarm exits 1; before, the job still said `ok`. The patch is saved. If the change could not be read back at all, the copy on the host is kept.
- **Resume after a refused command.** A worker with `resume_args` (the `agy@worker1` template has it) continues the same conversation when agy stops at a command its allowlist refuses, up to `max_resumes` times. Work that is still unfinished comes back as an unapplied patch with status `partial`.
- **Command lists for agy edit jobs.** `swarm --setup-host` writes `setup_host.agy_edit_permissions` to its own settings file on the host. Only edit jobs use it.
- **Keys are removed from prompts.** API keys, tokens, private keys and `password=...` values become `[REDACTED]` before a worker sees them.
- **Job journal.** `~/.cache/swarm/jobs.jsonl` gets a start row and an end row per worker run, without the prompt text.
- **`remote_path`.** One list of dirs put in front of `PATH` for remote jobs.
- **Opt-in Carbon specialists.** `agy-carbon-architect` (read-only) and `agy-carbon-engineer` (edits) run on Gemini Carbon High. They are never picked automatically and need an `AGY-REASON:` line in the prompt.
- **Tests.** The swarm tests cover all of the above with fake `ssh`, `rsync` and agy.

Existing installs: run `./install.sh` again (it links the new `patch_collect.py`). Your own `~/.config/swarm/swarm.json` is not changed; copy the new keys (`max_resumes`, `remote_path`, `patch`, `agy_edit_permissions`, and the `agy@worker1` lines) from `swarm/swarm.json` if you want them.

## 1.3.0 (2026-12-21): remote workers, setup-host, proxy forward, WSL helper

- **Remote workers.** A worker with `"host"` (an ssh alias) runs over ssh. swarm uses `BatchMode=yes` and `ConnectTimeout=8`, runs the worker in `~/swarm-jobs/<job>` under a remote timeout with `nice` and `ionice`, and checks the bin once per run. An unreachable host or a missing bin falls through to the next worker.
- **Shipping work.** A `-C` dir or an `--edit` job is copied there with rsync. Build junk, secret files and files over 50 MB are left out, and the result warns about any secret file it left out. An edit job's change comes back as a patch that is applied only if it applies cleanly. The remote copy is deleted afterwards.
- **One level only, remotely.** The leaf env goes on the remote command line, and a remote worker's prompt starts with a leaf line, so a nested `swarm` there exits 3.
- **`swarm --setup-host HOST [--dry-run]`.** Makes a host a leaf worker. It ships skills (with secret files and the `setup_host.skill_excludes` globs left out) and the standalone `leaf_guard.py` and `leaf_config.py`. Optional `rtk` and `tokensave` copies are tested on the host before they replace anything: a build that does not run there (for example `SIGILL`) is skipped and the old copy kept. Then it merges the guard, agy's skills entry, and any tool whose check runs into the host's Claude Code and agy configs. It never ships swarm, your config, router hooks or credentials.
- **Optional proxy forward.** With the `headroom` block enabled, a worker that has `headroom_env` reaches a local proxy through `ssh -R` on a per-job port. The port is health-checked on the host and retried. If the proxy is down, the job runs direct. Off by default.
- **`swarm/wsl_ssh_proxy.py`.** An ssh `ProxyCommand` that reaches a WSL distro through the Windows OpenSSH server (`sshd -i` per connection, banner check, short retry). The README has the ssh config and WSL1 notes.
- **Example config.** Disabled templates `claude@worker1` and `agy@worker1`, plus `headroom` and `setup_host` blocks.
- **Leaf guard.** `swarm/leaf_guard.py` is the standalone one-level guard for leaf machines. It reads agy's hook input and Claude Code's. `install.sh` links the swarm helpers into `${XDG_DATA_HOME:-~/.local/share}/swarm/`.
- **Shell guard.** The self-pool check in `guard_shell.py` no longer probes remote hosts.
- **Tests.** The swarm tests cover remote runs, `--setup-host` and the proxy forward with fake `ssh` and `rsync`, plus `leaf_config.py` and the WSL proxy. `run_all.sh` checks the helper links.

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
