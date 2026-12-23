# AGY Worker Harness

![A pirate airship floating above the sea, linked to six lantern-lit worker skiffs: one lead, many workers](assets/hero.jpg)

A plugin for the Google Antigravity CLI (`agy`) that makes the main session act as a lead. The lead (Gemini Carbon High) keeps the planning and judgment and hands each job to the worker tier that suits it: design to an architect, code to an execution worker, small edits to a fast coder, long reads to a read worker, lookups to the lightest tier. Code and security reviews go to read-only reviewer agents that check every finding against the file. Bounded leaf jobs can go to free workers outside agy through the bundled `swarm`, with fallback when one is down or out of quota, so the leader's Gemini pool is kept for judgment. A context hook pairs with agy's own auto-compaction at 250K tokens, so the session never stops to ask you to compact.

Using Claude Code? See [claude-code-worker-harness](https://github.com/jollyroger1480/claude-code-worker-harness), the same idea for Claude Code. It ships the same `swarm`.

**Support and links.** Free to use. If it saved you time, a tip is welcome but never expected.

- Tip (Cash App): [$jollyroger1480](https://cash.app/$jollyroger1480)
- Bitcoin: `bc1qydycnf5pjhez5d0mrgmmumyv2g5nc63mwet89j`
- eBay store: [Buccaneer Salvage](https://www.ebay.com/str/buccaneersalvage)
- YouTube: [@BuccaneerSalvage](https://www.youtube.com/@BuccaneerSalvage)
- X: [@jollyroger1480](https://x.com/jollyroger1480)

## The routing idea

Every `invoke_subagent` call goes through one PreToolUse hook, `hooks/guard_subagent.py`. It reads the role and the top of the prompt, works out what kind of job it is, and sets `TypeName` and `Model` for the matching worker.

| Role | Agent (`agents/*.md`) | `Model` tier | Meant for (id, effort) | Tools |
|---|---|---|---|---|
| Leader | main session | - | `gemini-4-carbon-high`, high | all |
| Carbon architect (opt-in) | `agy-carbon-architect` | `Gemini Carbon (High)` | `gemini-4-carbon-high`, high (requires `AGY-REASON:`) | read-only |
| Carbon engineer (opt-in) | `agy-carbon-engineer` | `Gemini Carbon (High)` | `gemini-4-carbon-high`, high (requires `AGY-REASON:`) | edit |
| Architect | `agy-architect` | `pro` | `gemini-4-neon-xhigh`, xhigh | read-only |
| Review | `agy-code-reviewer`, `agy-security-reviewer` | `pro` | `gemini-4-neon-high`, high | read-only |
| Code | `agy-exec` | `pro` | `gemini-4-neon-medium`, medium | edit |
| Fast code | `agy-fast-coder` | `flash` | `gemini-4-hydrogen-medium`, medium | edit |
| Read | `agy-read` | `flash` | `gemini-4-hydrogen-low`, low | read-only |
| Lookup | `agy-lookup` | `flash_lite` | `gemini-helium-low`, low | read-only |
| Free lane | `swarm` (outside agy) | - | whatever you configure | per worker |

agy's `invoke_subagent` and agent frontmatter normally take the tier aliases `inherit | flash | pro | flash_lite` (plus `"Gemini Carbon (High)"` only for the two opt-in Carbon specialists with `AGY-REASON:`), and the server decides which Gemini model a tier runs. The exact ids and efforts in `hooks/routing.json` are for `agy -p --model <id>` calls and for members of agy's native `/swarm` board. Sub-agents never need them: Google maps each tier alias to a current model. The ids are the ones `agy models` showed when this was built; check yours with `agy models`, or run `bin/agy-check-models`, which compares the ids in `routing.json` with `agy models` and prints `STALE` for ids agy no longer offers and `NEW` for model families `routing.json` does not use (it only reports; families you skip on purpose go in `models_known_unused`). All Gemini models share one weekly pool with the leader (`agy usage`), so bounded jobs go to the free lane first, and `agy-carbon-architect` / `agy-carbon-engineer` are never auto-routed.

Rules the guard applies:

- A vague spawn goes to `agy-read`. Hard-thinking words (debug, root cause, investigate, race, deadlock and similar) never land on read or lookup.
- Architecture is checked first, then review, then execution, so "review this patch" goes to a reviewer, and "security review of ..." goes to `agy-security-reviewer`.
- A read or lookup job that asks for an expensive model is refused unless the prompt has `AGY-REASON: <why>`.
- A display name or model id in `Model` ("Gemini Neon (High)") is mapped to its tier, because agy would refuse it and a refused call costs a resend.
- Self-contained chores (rewrite a paragraph, suggest names, turn a table into CSV) are refused as subagents and pointed at `swarm`, or done inline.
- `image-generator` and `browser` subagents pass through untouched. Bad hook input never blocks a call.

## Free workers: swarm

`swarm/swarm.py` (installed as `swarm`) sends a job to free workers outside agy, by kind of job. Each kind (`code`, `review`, `research`, `read`, `ideas`) has a lane: an ordered list of workers. The first available worker gets the job; if it fails, times out, prints an error reply or hits a quota, the next one is tried. A quota hit benches a worker for an hour, or until the reset time it reports; a failure benches it for five minutes. Each worker runs in its own process group, so a timeout kills the whole tree. Workers that cost money are refused unless you mark them `allowed`.

```bash
swarm --probe                                   # which workers are available (add --live to send each a test prompt)
swarm -k code -C ~/repo --edit "Add unit tests for parser.py"
swarm -k review --fanout 2 -C ~/repo "Review git diff HEAD for bugs"   # same job to 2 workers
swarm -w openai-compat "Draft ten edge-case inputs for an email parser"
swarm --batch jobs.jsonl                        # one {"kind","prompt","dir","edit"} per line, run in parallel
swarm --dry-run -k code "..."                   # show the plan, run nothing
```

Output is one JSON line per job; full outputs are in `~/.cache/swarm/runs/` (pruned after 3 days). `~/.cache/swarm/jobs.jsonl` gets one row when a worker starts and one when it ends, without the prompt text. When every worker in the lane is down, swarm says so and the leader does the job itself.

### Choosing workers and lanes

You decide what swarm uses. The config is `~/.config/swarm/swarm.json` (installed from `swarm/swarm.json` only if you have none; set `SWARM_CONFIG` to use another file). It ships with three example workers:

- `openai-compat`: any free OpenAI-compatible chat endpoint (a local llama.cpp, vLLM or LM Studio server, or a provider's free tier), through the small `swarm-openai-chat` helper. Set `SWARM_OPENAI_BASE_URL`, `SWARM_OPENAI_MODEL` and, if needed, `SWARM_OPENAI_API_KEY`. Text only, no tools.
- `agent-cli`: a template for any coding agent CLI that can read and edit a repo. Point `bin`, `argv_read` and `argv_edit` at one you have and delete its `disabled` line.
- `agy`: agy itself in `plan` (read) or `accept-edits` (edit) mode.

To choose:

- **Turn a worker on or off** with `"enabled": false` (or a `"disabled": "why"` line). A worker is also skipped when its program is not on `PATH` or a variable in its `needs_env` is unset.
- **Change who goes first** by reordering the lane lists under `lanes`. Remove a worker from a lane to keep it off that kind of job.
- **Add a worker**: a name under `workers` with `bin`, `cost` (`"free"`, or anything else plus `"allowed": true`), `argv_read`, and `argv_edit` if it may edit files. `{prompt}` and `{dir}` are filled in per job. Then list it in the lanes that should use it.
- Run `swarm --probe` (or `swarm --probe --live`) to see what is up.

### Why agy is last, and the guard that keeps it there

A swarm job that lands on the `agy` worker spends the same Gemini pool as the Carbon leader, so it is not free from inside agy. The bundled config lists `agy` last in every lane, and the shell hook (`hooks/guard_shell.py`) refuses `swarm -w agy ...` and any swarm call whose first available worker would be agy. It is on by default. To change that:

- one call: prefix the command with `AGY_SWARM_SELF=1`;
- a whole session: `export AGY_SWARM_SELF=1` before starting agy;
- for good: set `"block_self": false` under `"swarm"` in `hooks/routing.json`.

If you run swarm from Claude Code or a plain shell, agy is just another worker and nothing is blocked.

## Remote workers (optional)

A worker can run on another machine over ssh. Give it `"host"`: an ssh alias that logs in with a key. swarm uses `BatchMode=yes` and `ConnectTimeout=8`, so a password prompt counts as down. A `bin` or argv path that starts with `~/` means the remote home. The bundled config has two templates, `claude@worker1` and `agy@worker1`, which are off by default. To use one: set `host`, log in to that CLI on the remote machine, run `swarm --setup-host <host>`, and delete the `disabled` line.

```bash
swarm -w claude@worker1 -C ~/repo "Explain the retry logic in client.py"
swarm -w claude@worker1 -C ~/repo --edit "Add a test for the empty-input case"
swarm --setup-host worker1 --dry-run    # print the setup steps, run nothing
```

How a remote job runs:

- **Check.** swarm checks `bin` on the host with `command -v`, once per run. If the host is unreachable or the bin is missing, the worker is skipped and the next one in the lane is tried. `swarm --probe` and `--dry-run` show the host.
- **Run.** The argv runs in `~/swarm-jobs/<job>/` under `timeout`, `nice -n 10` and `ionice -c3`. Every argument is shell-quoted.
- **Ship.** A job with `-C`, or any `--edit` job, first copies the dir there with rsync. Some files are left out:
  - build junk: `node_modules`, `target`, `build`, `.venv`, `venv`, `__pycache__`, `.pytest_cache`;
  - secret files: `.env*`, `*.env`, `*.pem`, `*.key`, `*.p12`, `*.pfx`, `credentials*`, `.netrc`, `.git-credentials`, `auth.json`, `*token*.json`, and ssh keys such as `id_rsa*`;
  - any file over 50 MB.

  The result row warns when a secret file was left out. Nothing is rsynced with `--delete`. A read job without `-C` ships nothing.
- **Bring back.** An edit job snapshots the copy in a side git dir. When the worker is done, its change comes back as a `git diff --binary` patch.
  - The patch holds changed files plus new files that look like source. Git-ignored files, build dirs (a new dir with a `CMakeCache.txt` or `CACHEDIR.TAG` in it), nested repos, new binaries, files over 1 MB and secret files stay out. The result row lists them in `patch_skipped`. The `patch` block in the config changes these rules.
  - The patch is applied here only if `git apply --check` passes. Otherwise the status is `patch-failed`, swarm exits 1, and the row names the saved patch file. The job is not handed to another worker, because the work is already done.
  - The remote copy is deleted after the job, unless the change could not be read back. Then the row says where it is.
- **PATH.** `remote_path` in the config lists the dirs put in front of the job's `PATH` when they exist on the host, so tools such as `cargo` are found. Globs work (`~/.nvm/versions/node/*/bin`).
- **Resume after a refused command.** `agy -p` ends its run at the first command its allowlist refuses. A worker with `resume_args` continues the same conversation in the same job dir, at most `max_resumes` times and within the job's timeout. If it is still refused, the edits come back as a saved patch that is not applied, with status `partial`.
- **One level only.** `SWARM_DEPTH`, `SWARM_LEAF` and the worker's own `env` go on the remote command line. A `swarm` started there refuses to run (exit 3). The prompt starts with the worker's `prompt_prefix`. A remote worker without a prefix gets a default line that says it is a leaf worker. The Claude template also passes `--disallowedTools "Agent Task"`.
- **Keys are taken out of prompts.** API keys, tokens, private keys and `password=...` style values are replaced with `[REDACTED]` before any worker, local or remote, sees the prompt. This is a safety net that matches known patterns: still keep keys and private data out of prompts.

### Set up a leaf machine: `swarm --setup-host HOST`

This makes HOST a leaf worker. Running it twice is safe. `--dry-run` prints each step's command and runs nothing. The steps, in order:

1. **dirs**: creates `~/.agents/skills`, `~/.gemini/config`, `~/.local/bin` and `~/.local/share/swarm-leaf`. If `~/.claude/skills` is missing, it becomes a link to `~/.agents/skills`. If `~/.local/bin/claude` is missing or dangling, it is linked to the newest native Claude Code install.
2. **skills**: copies `setup_host.skills_dir` (default `~/.claude/skills`, links resolved) to the host's `~/.agents/skills`. Secret files and any skill folder that matches a glob in `setup_host.skill_excludes` are left out. Exclude skills that hold account access or write to live systems. If the host's `~/.claude/skills` is a real folder, the skills are copied into it too.
3. **leaf-files**: copies `swarm/leaf_guard.py` and `swarm/leaf_config.py` to `~/.local/share/swarm-leaf/`. `leaf_guard.py` is a standalone copy of the one-level guard that understands both the Claude Code and the agy hook format.
4. **bin:NAME** (optional): handles each tool in `setup_host.bins` (default `rtk` and `tokensave`) that is installed here and has a different `--version` on the host:
   - It is copied to `~/.local/bin/.NAME.swarm-new`, zstd-compressed when both ends have zstd, with `rsync --partial` over its own ssh connection.
   - It is run there with `--version` before it replaces anything. If it does not run, the new copy is deleted, the host's own binary stays, and the step says `skipped`. One example is a build that uses AVX2 on a CPU without it: it dies with `SIGILL` (rc 132).
   - A tool step never stops the run.
5. **config**: `leaf_config.py` runs on the host and merges the configs. Every other key and hook is kept.
   - The guard goes into `~/.claude/settings.json` (PreToolUse `Bash|Agent|Task`) and `~/.gemini/config/hooks.json` (group `swarm-leaf-guard`, on `run_command` and `invoke_subagent`).
   - agy's skills entry goes into `~/.gemini/config/skills.json`.
   - The command lists in `setup_host.agy_edit_permissions` go into `~/.local/share/swarm-leaf/agy-edit.json`. Only agy edit jobs use that file (`agy --settings`); your own agy settings stay as they are.
   - A tool is wired only if its check command runs on that host. That covers `rtk hook claude`, `rtk hook antigravity`, and the tokensave MCP server in `~/.claude.json` and `~/.gemini/config/mcp_config.json`.
   - An empty file counts as `{}`. A symlinked config is updated at its target. A file that is not valid JSON is left alone, and the run fails.

It never ships swarm, your swarm config, router hooks, agents or credentials. Logins stay on the host.

### Optional: a local proxy for remote jobs

Say you run a local API proxy here, for example [Headroom](https://github.com/chopratejas/headroom) on `http://127.0.0.1:8787`. Remote jobs can use it without the proxy being opened to the network. This is off by default. To turn it on:

1. In the `headroom` block of the swarm config, set `"enabled": true` and point `url` at your proxy. `SWARM_HEADROOM_URL` overrides `url`.
2. Give the worker `"headroom_env"`: the env var its CLI reads, such as `ANTHROPIC_BASE_URL`.

For each job, swarm opens its own ssh connection with `-R 127.0.0.1:<port>:<proxy>` and `ExitOnForwardFailure=yes`, with no connection sharing. The port is `port_first + hash(job id) % port_count`. The env var is set to `http://127.0.0.1:<port>` for that job only.

Before the worker starts, the host checks that `<port><health_path>` answers with `health_match`. This check is needed because sshd can bind the forward on `::1` alone and still report success, so a port someone else holds on `127.0.0.1` would otherwise go unnoticed. A bad port is retried on a new port, up to `tries` times. Then, or if the proxy is down here, the job runs direct. The `headroom` field in the result row says which happened.

### Windows workers through WSL

`swarm/wsl_ssh_proxy.py` lets a WSL distro on a Windows machine act as a worker, with no sshd listening inside WSL. The installer also puts it in `~/.local/share/swarm/`. For each connection, it logs in to the Windows OpenSSH server and starts `sshd -i` in the distro. Add this to your ssh config:

```
Host winbox-wsl
    User you
    ProxyCommand python3 ~/.local/share/swarm/wsl_ssh_proxy.py winbox Ubuntu-24.04
    ControlMaster auto
    ControlPath ~/.ssh/cm-%r@%h:%p
    ControlPersist 15m
    ConnectTimeout 8
```

`winbox` is your ssh alias for the Windows login. It needs key auth and the Windows OpenSSH server with its default `cmd.exe` shell. In the distro you need:

- `openssh-server` installed;
- your public key in `~/.ssh/authorized_keys`;
- `wsl -d <distro> -u root` allowed.

Sometimes WSL prints an error instead of the SSH banner. WSL1 does this when a start races the instance shutting down. The proxy then retries for up to 7 seconds. Then use `host: "winbox-wsl"` in a worker.

WSL1 notes:

- **Loader errors.** Some newer binaries fail to start on WSL1 with an exec-format or loader error, because WSL1's loader trips over their `PT_INTERP` program header. Start them through the dynamic loader instead. Use a wrapper script such as `exec /lib64/ld-linux-x86-64.so.2 /path/to/real-binary "$@"`, and point the worker's `bin` and argv at the wrapper.
- **apt and systemd-sysusers (optional tip, at your own risk).** Package upgrades can fail in scripts that call `systemd-sysusers`, since WSL1 has no systemd. One workaround is `sudo dpkg-divert --local --rename --add /usr/bin/systemd-sysusers && sudo ln -s /bin/true /usr/bin/systemd-sysusers`. To undo it, remove the link, then run `sudo dpkg-divert --local --rename --remove /usr/bin/systemd-sysusers`.

## One level only

Only the leader delegates. A worker does its one job and reports back; it does not start more workers or sub-agents. If it gets stuck, or the job turns out bigger than the brief, it stops and tells the leader what it found and what it needs. Chains of workers hiring workers burn the shared pool and lose track of the goal.

- **Who is a worker.** agy gives a sub-agent's hook calls a `conversationId` that differs from `rootConversationId`; the leader's calls have them equal. A job that `swarm` started has `SWARM_LEAF=1` (and `AGY_HARNESS_LEAF=1` for an agy worker) in its environment.
- **What is denied.** For a worker, `guard_subagent.py` denies every `invoke_subagent`, and `guard_shell.py` denies a command that starts a worker: `swarm`, `grok-leaf`, `swarm-openai-chat`, `agy -p`, `claude -p`, `gemini -p`, `grok -p`, `codex exec`. A command that only mentions them (`grep swarm`, `echo "agy -p"`) is allowed. Add your own dispatcher names, comma-separated, in `AGY_HARNESS_LEAF_WORKERS`.
- **swarm.** Every worker swarm starts gets `SWARM_DEPTH=1`, and `swarm` exits with code 3 inside a swarm job.
- **Leaf machines.** `swarm --setup-host` installs `swarm/leaf_guard.py` on a remote worker. It is a standalone copy of the guard that reads both agy and Claude Code hook input.
- Every agent file and `rules/AGENTS.md` state the rule, so the model knows to report back rather than hit the guard.

## Other pieces

- `hooks/guard_shell.py` (PreToolUse `run_command`) also refuses self-matching `pgrep -f` wait loops (they find their own shell and never end) and anything in your own `shell_deny` list in `routing.json`: entries of `{"pattern": regex, "reason": text, "override": "SOME_VAR=1"}`. The list is empty by default; `_shell_deny_example` shows the shape.
- `hooks/context_budget.py` (PreInvocation, once per user turn): a private note at 150K (hand long reads to the read and lookup workers or `swarm`) and at 200K (compaction is close; keep open work in the task list). It never asks you to compact and tells agy not to talk about context size. agy compacts by itself; set `AGY_CLI_AUTO_COMPACT_OVERRIDE=250K` in your shell profile so it does so at 250K.
- `hooks/session_banner.py` (SessionStart): a one-line routing summary from `routing.json`, and whether the free lane is on.
- `bin/agy-check-models`: a notify-only check that the exact model ids in `routing.json` are still offered by `agy models` (exit 1 when something is stale or new; run it from this folder now and then).
- `rules/AGENTS.md`: the always-on routing rules agy reads. `skills/agy-harness` and `skills/agy-free-lane`: the same table and the swarm how-to as skills.

## Requirements

- Google Antigravity CLI (`agy`) with plugin support.
- Python 3.9 or newer, standard library only. Bash and coreutils.
- Optional: free workers for `swarm` (an OpenAI-compatible endpoint, an agent CLI).
- Optional, for remote workers: `ssh` and `rsync` here; `ssh`, `rsync`, `git`, `python3`, `timeout`, `nice` and `ionice` on the host; `zstd` on both ends to compress tool copies.

## Install

```bash
git clone https://github.com/jollyroger1480/agy-worker-harness.git
cd agy-worker-harness
tests/run_all.sh
./install.sh --dry-run    # shows every link it would make
./install.sh
```

What it does:

- Links the plugin dir `${AGY_PLUGIN_DIR:-~/.gemini/config/plugins/agy-harness}` to this folder, so a `git pull` here updates the install. A real folder already there is moved to `${XDG_STATE_HOME:-~/.local/state}/agy-harness/backups/` first.
- Links `swarm` and `swarm-openai-chat` into `${AGY_BIN_DIR:-~/.local/bin}`. To use a swarm you already have (for example from claude-code-worker-harness), pass `--swarm /path/to/swarm.py` or set `SWARM=/path/to/swarm.py`. A real `swarm` file already in the bin dir is kept as it is. `leaf_guard.py`, `leaf_config.py` and `wsl_ssh_proxy.py` are linked into `${XDG_DATA_HOME:-~/.local/share}/swarm/`.
- Copies the example swarm config to `~/.config/swarm/swarm.json` only if you have none.
- `--no-swarm` installs only the plugin and skips the free lane. `--uninstall` removes the links it made; your swarm config stays.

Then edit the workers in your swarm config, run `swarm --probe`, set `AGY_CLI_AUTO_COMPACT_OVERRIDE=250K` in your shell profile, and start a new agy session.

## Tests

```bash
tests/run_all.sh
```

It syntax-checks the Python and JSON, runs the router, hook and one-level tests (sample hook JSON in, decisions out, with a fake swarm) and the model-check tests (a mocked `agy models`), runs the swarm tests with fake workers, fake `ssh` and `rsync`, and a throwaway local HTTP server (no real model or host is called; remote jobs and `--setup-host` run against a temp dir), and runs `install.sh` with `--dry-run`, for real, again, with `SWARM=`, with `--no-swarm` and with `--uninstall` against a throwaway HOME. Nothing touches your real config.

## Known issues and honest limits

- **Model ids are examples.** The ids in `routing.json` are the ones this was built with. agy's own subagent calls only use the tier aliases, so a stale id only affects `agy -p --model` calls and swarm-board members.
- **The classifier is keyword based.** Odd phrasing can land a job on the wrong worker; `AGY-REASON:` and an explicit `TypeName` override it.
- **Rerouted calls are allowed.** When the guard rewrites a call it answers `allow`.
- **Free workers are only as good as their checks.** A free model's answer is a draft; have `agy-code-reviewer` check code before calling it done.
- **Remote jobs send prompts as is.** swarm does not scrub prompts for keys. It leaves secret files out of a ship, but anything you paste into the prompt reaches the host and the worker's model.
- **Linux first.** Built and tested on Linux; macOS should work; Windows is untested.

## Also uses or credits

- The worker-routing idea comes from two public posts on X: [one](https://x.com/LanzhiAI/status/2122212822138650873) and [two](https://x.com/everyday_1123/status/2122192621099741497).
- [claude-code-worker-harness](https://github.com/jollyroger1480/claude-code-worker-harness): the Claude Code version, and the home of `swarm`.

## Support and links

Tips and links are at the [top of this page](#agy-worker-harness). Thank you.

Not affiliated with Google or Anthropic. Antigravity and Gemini are Google's; Claude and Claude Code are Anthropic's.

License: MIT. See [CHANGELOG.md](CHANGELOG.md) for changes.
