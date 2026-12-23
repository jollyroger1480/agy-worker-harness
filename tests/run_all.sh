#!/usr/bin/env bash
# Run every check in the repo. Touches nothing outside a throwaway temp HOME.
set -euo pipefail

ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
export PYTHONDONTWRITEBYTECODE=1

echo "[1/5] Syntax check Python files..."
for f in "$ROOT"/hooks/*.py "$ROOT"/tests/*.py "$ROOT"/swarm/*.py "$ROOT"/swarm/swarm-openai-chat "$ROOT"/bin/agy-check-models; do
  python3 -I -c 'import ast,sys; ast.parse(open(sys.argv[1]).read(), sys.argv[1])' "$f"
done

echo "[2/5] Validate JSON & Bash scripts..."
python3 -c '
import json, pathlib, sys
root = pathlib.Path(sys.argv[1])
for rel in ("plugin.json", "hooks.json", "hooks/routing.json", "swarm/swarm.json"):
    json.loads((root / rel).read_text(encoding="utf-8"))
' "$ROOT"
bash -n "$ROOT/install.sh"
bash -n "$ROOT/tests/run_all.sh"

echo "[3/5] Router, hook, one-level and model-check tests..."
python3 -m unittest discover -s "$ROOT/tests" -p "test_agy_harness.py"
python3 -m unittest discover -s "$ROOT/tests" -p "test_leaf.py"
python3 -m unittest discover -s "$ROOT/tests" -p "test_check_models.py"

echo "[4/5] Swarm tests..."
TMP_HOME="$(mktemp -d)"
trap 'rm -rf "$TMP_HOME"' EXIT
SWARM_CACHE="$TMP_HOME/swarm-cache" python3 -m unittest discover -s "$ROOT/tests" -p "test_swarm.py"

echo "[5/5] install.sh (--dry-run, install, re-install, --uninstall) in an isolated HOME..."
export HOME="$TMP_HOME" XDG_CONFIG_HOME="$TMP_HOME/.config" XDG_STATE_HOME="$TMP_HOME/.state" XDG_DATA_HOME="$TMP_HOME/.local/share"
B="$TMP_HOME/.local/bin"
P="$TMP_HOME/.gemini/config/plugins/agy-harness"
mkdir -p "$P"
echo old > "$P/plugin.json"
"$ROOT/install.sh" --dry-run >/dev/null
test ! -L "$P" && test ! -e "$B/swarm"                                       # dry run changed nothing
"$ROOT/install.sh" >/dev/null
test "$(readlink -f "$P")" = "$ROOT"
test "$(readlink -f "$B/swarm")" = "$ROOT/swarm/swarm.py"
test "$(readlink -f "$B/swarm-openai-chat")" = "$ROOT/swarm/swarm-openai-chat"
test -f "$XDG_CONFIG_HOME/swarm/swarm.json"
for f in leaf_guard.py leaf_config.py patch_collect.py wsl_ssh_proxy.py; do                    # setup-host files linked
  test "$(readlink -f "$TMP_HOME/.local/share/swarm/$f")" = "$ROOT/swarm/$f"
done
ls "$XDG_STATE_HOME"/agy-harness/backups/*-install/agy-harness/plugin.json >/dev/null   # old copy parked, not deleted
SWARM_CACHE="$TMP_HOME/swarm-cache" "$B/swarm" --dry-run -k ideas "hello" >/dev/null || true   # runs from the link
rc=0; SWARM_DEPTH=1 SWARM_CACHE="$TMP_HOME/swarm-cache" "$B/swarm" --dry-run -k ideas "hello" >/dev/null 2>&1 || rc=$?
test "$rc" -eq 3                                                              # refuses inside a swarm job
echo '{"workers":{},"lanes":{"ideas":[]}}' > "$XDG_CONFIG_HOME/swarm/swarm.json"
"$ROOT/install.sh" >/dev/null                                                 # idempotent
test "$(readlink -f "$P")" = "$ROOT"
grep -q '"workers":{}' "$XDG_CONFIG_HOME/swarm/swarm.json"                    # user config kept
# An existing SWARM path is linked instead of the bundled one.
mkdir -p "$TMP_HOME/other" && cp "$ROOT/swarm/swarm.py" "$TMP_HOME/other/swarm.py"
SWARM="$TMP_HOME/other/swarm.py" "$ROOT/install.sh" >/dev/null
test "$(readlink -f "$B/swarm")" = "$TMP_HOME/other/swarm.py"
"$ROOT/install.sh" --uninstall >/dev/null
test ! -e "$P" && test ! -e "$B/swarm" && test ! -e "$B/swarm-openai-chat"
test ! -e "$TMP_HOME/.local/share/swarm/leaf_guard.py"                       # leaf links removed
test -f "$XDG_CONFIG_HOME/swarm/swarm.json"                                  # config kept on uninstall
# --no-swarm installs only the plugin link; a user's own swarm file is never replaced.
"$ROOT/install.sh" --no-swarm >/dev/null
test -L "$P" && test ! -e "$B/swarm"
echo "#!/bin/sh" > "$B/swarm"
"$ROOT/install.sh" >/dev/null
test ! -L "$B/swarm" && grep -q '^#!/bin/sh' "$B/swarm"
"$ROOT/install.sh" --uninstall >/dev/null
test -f "$B/swarm"                                                            # not ours, kept
test -e "$ROOT/plugin.json"                                                   # uninstall never touches the source

echo "ALL TESTS PASSED."
