#!/usr/bin/env bash
# Register `physpi` as a shell command for this checkout.
#
# Creates ~/.local/bin/physpi -> <this repo>/scripts/pi.sh, so typing
# `physpi` anywhere launches pi with ONLY this project's context/skills
# (pi.sh cd's to the repo root and resolves through the symlink). Idempotent —
# re-run it after moving or merging the repo to re-point the command.
set -euo pipefail

self="$(readlink -f "${BASH_SOURCE[0]}")"
repo="$(cd "$(dirname "$self")/.." && pwd)"
target="$repo/scripts/pi.sh"
bin_dir="$HOME/.local/bin"
link="$bin_dir/physpi"

mkdir -p "$bin_dir"
ln -sf "$target" "$link"
echo "linked  $link -> $target"

# make sure ~/.local/bin is on PATH for future shells
marker="# physpi: ensure ~/.local/bin on PATH"
rc="$HOME/.bashrc"
if ! grep -qF "$marker" "$rc" 2>/dev/null; then
  {
    echo ""
    echo "$marker"
    echo 'case ":$PATH:" in *":$HOME/.local/bin:"*) ;; *) export PATH="$HOME/.local/bin:$PATH" ;; esac'
  } >> "$rc"
  echo "added   ~/.local/bin to PATH in $rc"
fi

case ":$PATH:" in
  *":$bin_dir:"*) echo "ready   run: physpi" ;;
  *) echo "ready   run 'source ~/.bashrc' (or open a new shell), then: physpi" ;;
esac
