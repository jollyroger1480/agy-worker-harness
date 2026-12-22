---
name: agy-free-lane
description: "Hand bounded jobs to the free lane (swarm: the free workers you configured) so the Carbon leader's Gemini pool is kept for judgment. Use for leaf code, tests, drafts, summaries and second-opinion reviews."
---

# Free lane = `swarm`

One dispatcher, bundled in `swarm/` (the same one claude-code-worker-harness ships). It tries the workers of a lane in order, falls back when one fails, benches a worker that hits a quota, and keeps full outputs in `~/.cache/swarm/runs/`. Workers and lanes live in `~/.config/swarm/swarm.json`.

```bash
swarm --probe                                              # who is up now
swarm -k code -C /path/to/repo --edit "Add unit tests for parser.py"
swarm -k review -C /path/to/repo "Review git diff HEAD for correctness bugs"
swarm -k ideas "Draft 10 edge-case inputs for an email parser"
swarm -w openai-compat -k research "Compare SQLite WAL vs JSONL for hook state"
swarm --batch jobs.jsonl                                   # many jobs in parallel
```

From agy, keep jobs off the `agy` worker (your own pool): name another worker with `-w`, or keep agy last in the lanes. The shell hook refuses agy-first calls unless `swarm.block_self` is false.

## Rules
1. Never send keys, tokens, `.env` values, customer data or private documents.
2. Output is a draft: read the diff, run the tests, check facts against the files before using it.
3. Edits need `-C <repo>`, never `$HOME`.
4. If swarm is not installed or reports `no-worker`, do the job inline or with an agy subagent.
