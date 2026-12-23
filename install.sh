#!/usr/bin/env bash
# Install or uninstall agy-harness as a global Antigravity plugin, plus the swarm free lane.
#
#   ./install.sh                 install (plugin link + swarm link + example swarm config)
#   ./install.sh --dry-run       print what would happen, change nothing
#   ./install.sh --uninstall     remove the links this script made
#   ./install.sh --no-swarm      skip the free lane (no swarm link, no swarm config)
#   ./install.sh --swarm PATH    link an existing swarm (same as SWARM=PATH ./install.sh)
#
# One copy: the plugin dir and the swarm command are symlinks into this folder, so a
# `git pull` here updates the install. Where things go:
#   plugin        -> ${AGY_PLUGIN_DIR:-$HOME/.gemini/config/plugins/agy-harness}
#   swarm         -> ${AGY_BIN_DIR:-$HOME/.local/bin}/swarm (and swarm-openai-chat)
#   swarm config  -> ${XDG_CONFIG_HOME:-$HOME/.config}/swarm/swarm.json, only if you have none
#   leaf files    -> ${XDG_DATA_HOME:-$HOME/.local/share}/swarm/ (leaf_guard.py, leaf_config.py,
#                    patch_collect.py, wsl_ssh_proxy.py: what `swarm --setup-host` ships, and the WSL ssh helper)
# A swarm that is already in the bin dir (for example from claude-code-worker-harness) is
# kept. A real file or folder in the plugin spot is moved to the backup folder first:
#   ${AGY_BACKUP_DIR:-${XDG_STATE_HOME:-$HOME/.local/state}/agy-harness/backups}
set -euo pipefail

SRC_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
PLUGIN_DEST="${AGY_PLUGIN_DIR:-$HOME/.gemini/config/plugins/agy-harness}"
BIN_DEST="${AGY_BIN_DIR:-$HOME/.local/bin}"
STATE_DIR="${XDG_STATE_HOME:-$HOME/.local/state}/agy-harness"
BACKUP_ROOT="${AGY_BACKUP_DIR:-$STATE_DIR/backups}"
LINKS="$STATE_DIR/links.txt"
SWARM_CFG="${XDG_CONFIG_HOME:-$HOME/.config}/swarm/swarm.json"
SWARM_SRC="${SWARM:-$SRC_DIR/swarm/swarm.py}"
SWARM_DATA="${XDG_DATA_HOME:-$HOME/.local/share}/swarm"

DRY_RUN=0
UNINSTALL=0
WITH_SWARM=1
while [[ $# -gt 0 ]]; do
  case "$1" in
    --dry-run) DRY_RUN=1 ;;
    --uninstall) UNINSTALL=1 ;;
    --no-swarm) WITH_SWARM=0 ;;
    --swarm) shift; [[ $# -gt 0 ]] || { echo "--swarm needs a path" >&2; exit 2; }; SWARM_SRC="$1" ;;
    -h|--help) sed -n '2,/^set -euo/p' "$0" | sed '$d' | sed 's/^# \{0,1\}//'; exit 0 ;;
    *) echo "Unknown option: $1" >&2; exit 2 ;;
  esac
  shift
done

run() {
  if [[ "$DRY_RUN" -eq 1 ]]; then
    printf '[dry-run]'
    printf ' %q' "$@"
    printf '\n'
  else
    "$@"
  fi
}

# Move a real file/dir out of the way into the backup folder (links are just removed).
park() {
  local path="$1" stamp
  if [[ -L "$path" ]]; then
    run rm -f "$path"
  elif [[ -e "$path" ]]; then
    stamp="$(date +%Y%m%d-%H%M%S)"
    run mkdir -p "$BACKUP_ROOT/$stamp-install"
    run mv "$path" "$BACKUP_ROOT/$stamp-install/$(basename "$path")"
  fi
}

# Make $2 a symlink to $1 and record it, so uninstall removes only what we made.
link() {
  local target="$1" dest="$2"
  if [[ "$(readlink -f "$dest" 2>/dev/null || true)" == "$(readlink -f "$target")" ]]; then
    return
  fi
  park "$dest"
  run ln -s "$target" "$dest"
  if [[ "$DRY_RUN" -eq 0 ]]; then
    mkdir -p "$STATE_DIR"
    grep -qxF "$dest" "$LINKS" 2>/dev/null || echo "$dest" >> "$LINKS"
  fi
}

if [[ "$UNINSTALL" -eq 1 ]]; then
  [[ -L "$PLUGIN_DEST" ]] && run rm -f "$PLUGIN_DEST"
  if [[ -f "$LINKS" ]]; then
    while IFS= read -r dest; do
      [[ -n "$dest" && -L "$dest" ]] && run rm -f "$dest"
    done < "$LINKS"
    run rm -f "$LINKS"
  fi
  echo "agy-harness links removed."
  [[ -f "$SWARM_CFG" ]] && echo "Your swarm config was kept: $SWARM_CFG"
  exit 0
fi

# Validate JSON configs before installing.
python3 -c '
import json, pathlib, sys
root = pathlib.Path(sys.argv[1])
for rel in ("plugin.json", "hooks.json", "hooks/routing.json", "swarm/swarm.json"):
    json.loads((root / rel).read_text(encoding="utf-8"))
' "$SRC_DIR"

run mkdir -p "$(dirname "$PLUGIN_DEST")"
if [[ "$(readlink -f "$PLUGIN_DEST" 2>/dev/null || true)" != "$SRC_DIR" ]]; then
  park "$PLUGIN_DEST"
  run ln -s "$SRC_DIR" "$PLUGIN_DEST"
fi
echo "Plugin: $PLUGIN_DEST -> $SRC_DIR"

if [[ "$WITH_SWARM" -eq 0 ]]; then
  echo "Free lane: skipped (--no-swarm). The hooks still work; swarm hints are just unused."
  exit 0
fi

[[ -f "$SWARM_SRC" ]] || { echo "install.sh: swarm not found at $SWARM_SRC" >&2; exit 1; }
run mkdir -p "$BIN_DEST"
if [[ -e "$BIN_DEST/swarm" && ! -L "$BIN_DEST/swarm" && -z "${SWARM:-}" && "$SWARM_SRC" == "$SRC_DIR/swarm/swarm.py" ]]; then
  echo "Swarm: kept your existing $BIN_DEST/swarm"
else
  link "$SWARM_SRC" "$BIN_DEST/swarm"
  echo "Swarm: $BIN_DEST/swarm -> $SWARM_SRC"
fi
if [[ ! -e "$BIN_DEST/swarm-openai-chat" || -L "$BIN_DEST/swarm-openai-chat" ]]; then
  link "$SRC_DIR/swarm/swarm-openai-chat" "$BIN_DEST/swarm-openai-chat"
fi
for f in leaf_guard.py leaf_config.py patch_collect.py wsl_ssh_proxy.py; do
  if [[ ! -e "$SWARM_DATA/$f" || -L "$SWARM_DATA/$f" ]]; then
    run mkdir -p "$SWARM_DATA"
    link "$SRC_DIR/swarm/$f" "$SWARM_DATA/$f"
  fi
done
if [[ -e "$SWARM_CFG" ]]; then
  echo "Swarm config: kept yours at $SWARM_CFG"
else
  run mkdir -p "$(dirname "$SWARM_CFG")"
  run cp "$SRC_DIR/swarm/swarm.json" "$SWARM_CFG"
  echo "Swarm config: $SWARM_CFG (example workers: edit it, then run swarm --probe)"
fi
case ":$PATH:" in *":$BIN_DEST:"*) ;; *) echo "Add $BIN_DEST to PATH to use swarm." ;; esac
