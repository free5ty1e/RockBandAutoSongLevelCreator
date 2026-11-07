#!/usr/bin/env bash
#
# setup_pi_persistence.sh — make the Pi coding agent's data survive devcontainer
# rebuilds by storing it in the WORKSPACE instead of the (ephemeral) home dir.
#
# WHY: ~/.pi dies with every devcontainer rebuild; only the workspace volume
# persists. This script migrates Pi's agent data (sessions, extensions, API-key
# auth, settings, model store, statusline scripts) into <workspace>/.pi/ and
# replaces each local path with a symlink, so a fresh container just needs
# Pi reinstalled + this script re-run (the .devcontainer/post-install.sh wiring
# does the re-run automatically).
#
# WHAT PERSISTS (symlinked from ~/.pi/agent into <workspace>/.pi/agent):
#   extensions/  sessions/  settings.json  auth.json  models-store.json
#   keybindings.json  mcp.json  models.json  config.json  *.sh (statuslines)
# WHAT STAYS LOCAL (per-container, never migrated):
#   install/  bin/   (the managed install + launcher binaries — reinstalled
#                     fresh each container; keeping them out of the workspace
#                     avoids shipping node_modules through the volume)
#
# The alternative supported mechanism is PI_CODING_AGENT_DIR (pi docs:
# docs/configuration.md) which relocates the WHOLE agent dir; symlinks are
# used here because they are installer-independent and keep install/ local.
#
# SAFETY: the script never deletes anything. Pre-existing local data is
# UNION-MERGED into the workspace (files only copied when missing); the
# original local items are moved into a timestamped backup dir
# (<agent-dir>/local-backup-<ts>/) before symlinking. Re-runs are idempotent
# (existing symlinks are reported and skipped).
#
# NOTE: run this while Pi is NOT running if possible. If a session is live,
# its open JSONL keeps writing to the moved-aside backup file (nothing is
# lost; restart Pi afterwards).
#
# Usage:
#   bash devscripts/setup_pi_persistence.sh            # migrate + link
#   bash devscripts/setup_pi_persistence.sh --check    # report only, no changes
#   bash devscripts/setup_pi_persistence.sh --agent-dir /x --workspace /y
#                                                   # explicit paths (for tests)

set -euo pipefail

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
AGENT_DIR="${HOME:-/home/vscode}/.pi/agent"
WORKSPACE="$(cd "$SCRIPT_DIR/.." && pwd)"
MODE="apply"

while [[ $# -gt 0 ]]; do
  case "$1" in
    --agent-dir) AGENT_DIR="$2"; shift 2 ;;
    --workspace) WORKSPACE="$2"; shift 2 ;;
    --check) MODE="check"; shift ;;
    -h|--help) grep '^#' "$0" | sed 's/^# \{0,1\}//'; exit 0 ;;
    *) echo "unknown arg: $1 (see --help)" >&2; exit 2 ;;
  esac
done

WS_AGENT="$WORKSPACE/.pi/agent"
PERSIST_DIRS=(extensions sessions)
PERSIST_FILES=(settings.json auth.json models-store.json keybindings.json mcp.json models.json config.json)

say() { echo "[pi-persist] $*"; }

# ---------------------------------------------------------------------------
# Stage 0 — resolve and report
# ---------------------------------------------------------------------------
if [[ "$MODE" == "check" ]]; then
  echo "[pi-persist] CHECK mode — no changes will be made."
  echo "  agent dir : $AGENT_DIR"
  echo "  workspace : $WORKSPACE (.pi/agent -> $WS_AGENT)"
  for d in "${PERSIST_DIRS[@]}"; do
    p="$AGENT_DIR/$d"
    if [[ -L "$p" ]]; then echo "  $d: LINKED -> $(readlink "$p")"
    elif [[ -d "$p" ]]; then echo "  $d: LOCAL (not persisted yet)"
    else echo "  $d: absent"; fi
  done
  for f in "${PERSIST_FILES[@]}"; do
    p="$AGENT_DIR/$f"
    if [[ -L "$p" ]]; then echo "  $f: LINKED"
    elif [[ -f "$p" ]]; then echo "  $f: LOCAL (not persisted yet)"
    else echo "  $f: absent"; fi
  done
  exit 0
fi

mkdir -p "$WS_AGENT"
say "workspace persistence dir: $WS_AGENT"
if [[ ! -d "$AGENT_DIR" ]]; then
  mkdir -p "$AGENT_DIR"
  say "created fresh agent dir: $AGENT_DIR (Pi not installed yet is fine — the symlinks will be picked up at install/login time)"
fi

# ---------------------------------------------------------------------------
# Stage 1 — MIGRATION: union-merge existing local data into the workspace
# (detection: an item that exists locally as a REAL file/dir carries data)
# ---------------------------------------------------------------------------
BACKUP_DIR="$AGENT_DIR/local-backup-$(date +%Y%m%d-%H%M%S)"
BACKUP_CREATED="no"
need_backup() {  # create the backup dir lazily on first use
  if [[ "$BACKUP_CREATED" == "no" ]]; then
    mkdir -p "$BACKUP_DIR"
    BACKUP_CREATED="yes"
  fi
}

for d in "${PERSIST_DIRS[@]}"; do
  src="$AGENT_DIR/$d"; dst="$WS_AGENT/$d"
  if [[ -L "$src" ]]; then
    say "$d: already linked -> $(readlink "$src")"
    continue
  fi
  mkdir -p "$dst"
  if [[ -d "$src" ]]; then
    # union-merge: copy only files the workspace does not already have
    n=0
    shopt -s dotglob nullglob
    for item in "$src"/*; do
      base="$(basename "$item")"
      if [[ ! -e "$dst/$base" && ! -L "$dst/$base" ]]; then
        cp -a "$item" "$dst/$base"; n=$((n+1))
      fi
    done
    shopt -u dotglob nullglob
    say "$d: migrated $n item(s) into the workspace (existing workspace files kept)"
  else
    say "$d: no local data to migrate"
  fi
done

for f in "${PERSIST_FILES[@]}"; do
  src="$AGENT_DIR/$f"; dst="$WS_AGENT/$f"
  if [[ -L "$src" ]]; then continue; fi
  if [[ -f "$src" ]]; then
    if [[ -f "$dst" ]] && ! cmp -s "$src" "$dst"; then
      # both exist and differ: keep BOTH — the local (fresher) version wins in
      # the workspace, the previous workspace version is kept as .bak-<ts>
      cp -a "$dst" "$dst.bak-$(date +%Y%m%d-%H%M%S)"
      say "$f: conflict — kept a backup of the workspace copy as $f.bak-*"
    fi
    cp -a "$src" "$dst"
    say "$f: migrated into the workspace"
  fi
done

# statusline / helper scripts at the agent root (*.sh) — symlinked individually
shopt -s nullglob
for s in "$AGENT_DIR"/*.sh; do
  base="$(basename "$s")"
  if [[ -L "$s" ]]; then continue; fi
  if [[ ! -f "$WS_AGENT/$base" ]]; then
    cp -a "$s" "$WS_AGENT/$base"
    say "$base: migrated into the workspace"
  fi
done
shopt -u nullglob

# ---------------------------------------------------------------------------
# Stage 2 — LINK: replace local items with symlinks into the workspace
# ---------------------------------------------------------------------------
link_item() {  # $1 = item name, $2 = kind (dir|file)
  local src="$AGENT_DIR/$1" dst="$WS_AGENT/$1"
  if [[ -L "$src" ]]; then return 0; fi
  if [[ "$2" == "dir" && -d "$src" ]]; then
    need_backup
    mv "$src" "$BACKUP_DIR/$1"
    ln -s "$dst" "$src"
    say "$1: MOVED to $BACKUP_DIR/$1 and linked -> $dst"
  elif [[ "$2" == "file" && -f "$src" ]]; then
    need_backup
    mv "$src" "$BACKUP_DIR/$1"
    ln -s "$dst" "$src"
    say "$1: MOVED to $BACKUP_DIR/$1 and linked -> $dst"
  elif [[ -e "$src" || -L "$src" ]]; then
    say "$1: WARNING - exists but is neither the expected kind nor a link; skipped" >&2
  else
    ln -s "$dst" "$src"
    say "$1: linked -> $dst (was absent locally)"
  fi
}

for d in "${PERSIST_DIRS[@]}"; do
  mkdir -p "$WS_AGENT/$d"   # ensure the symlink target exists before linking
  link_item "$d" dir
done
for f in "${PERSIST_FILES[@]}"; do
  if [[ -f "$WS_AGENT/$f" || -L "$AGENT_DIR/$f" ]]; then
    link_item "$f" file
  fi
done
shopt -s nullglob
for s in "$AGENT_DIR"/*.sh; do
  base="$(basename "$s")"
  if [[ -L "$s" ]]; then say "$base: already linked"; continue; fi
  need_backup
  mv "$s" "$BACKUP_DIR/$base"
  ln -s "$WS_AGENT/$base" "$s"
  say "$base: MOVED to $BACKUP_DIR/$base and linked -> $WS_AGENT/$base"
done
shopt -u nullglob

if [[ "$BACKUP_CREATED" == "yes" ]]; then
  say "backup of replaced local data: $BACKUP_DIR (kept; delete manually when satisfied)"
fi

# ---------------------------------------------------------------------------
# Stage 3 — workspace README (survives git via the .gitignore exception)
# ---------------------------------------------------------------------------
if [[ ! -f "$WORKSPACE/.pi/README.md" ]]; then
  cat > "$WORKSPACE/.pi/README.md" <<'EOF'
# .pi/ — workspace-persisted Pi agent data

This directory holds the Pi coding agent's persistent data so it survives
devcontainer rebuilds (the home directory does not). It is managed by
`devscripts/setup_pi_persistence.sh`, which the `.devcontainer/post-install.sh`
hook re-runs automatically on every container build.

- `agent/sessions/` — conversation transcripts
- `agent/extensions/` — Pi extensions (e.g. web-tools.ts: web_search + web_fetch)
- `agent/settings.json`, `agent/auth.json` — configuration + API credentials
  (auth.json holds SECRETS: this folder is git-ignored — never commit it)
- `agent/local-backup-*/` may exist under ~/.pi after a migration, not here.

The whole `.pi/` folder is git-ignored except this README. If Pi's launcher
starts acting oddly, re-run the setup script or inspect it with
`bash devscripts/setup_pi_persistence.sh --check`.
EOF
  say "wrote $WORKSPACE/.pi/README.md"
fi

say "DONE — Pi data now persists in $WS_AGENT"
say "Restart any running Pi sessions to pick up the links."
