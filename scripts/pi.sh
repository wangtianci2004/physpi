#!/usr/bin/env bash
# Launch pi with ONLY this project's context and skills — no pollution from
# global (~/.pi/agent/AGENTS.md, ~/.agents/skills/) or ancestor-directory
# resources (a Claude worktree nests inside the main checkout, so plain `pi`
# would also pull in the parent repo's AGENTS.md):
#
#   context: ./AGENTS.md only — scripts/pi-local.mjs patches pi's context
#            loader so the [Context] banner and system prompt keep just the
#            project-root entry (discovery itself stays on)
#   skills:  ./packages/agent/skills only  (-ns kills discovery; --skill
#            re-adds the project dir)
#
# Everything else (extensions from .pi/settings.json, /physpi command, model
# config) loads as usual. Extra args pass through: scripts/pi.sh -p "..."
set -euo pipefail
# resolve through symlinks so `physpi` (a symlink into ~/.local/bin created
# by scripts/install-physpi.sh) still finds this repo's root
self="$(readlink -f "${BASH_SOURCE[0]}")"
cd "$(dirname "$self")/.."
exec node scripts/pi-local.mjs \
  --no-skills --skill ./packages/agent/skills \
  "$@"
