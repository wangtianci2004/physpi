#!/usr/bin/env bash
# Ensures libOpenGL.so.0 is available (pymeshlab needs it for PBD remeshing).
# With sudo: apt install. Without sudo: vendor into <repo>/.local-libs/,
# which the runtime sandbox injects via LD_LIBRARY_PATH automatically.
set -euo pipefail

ROOT="$(cd "$(dirname "$0")/.." && pwd)"

if ldconfig -p 2>/dev/null | grep -q 'libOpenGL\.so\.0'; then
    echo "ok: libOpenGL.so.0 already present system-wide"
    exit 0
fi
if [ -f "$ROOT/.local-libs/libOpenGL.so.0" ]; then
    echo "ok: vendored libOpenGL.so.0 already in .local-libs/"
    exit 0
fi

if sudo -n true 2>/dev/null; then
    sudo apt-get update -qq && sudo apt-get install -y libopengl0
    echo "ok: installed libopengl0 via apt"
    exit 0
fi

echo "no sudo — vendoring libopengl0 into .local-libs/"
TMP="$(mktemp -d)"
trap 'rm -rf "$TMP"' EXIT
cd "$TMP"
apt-get download libopengl0
dpkg-deb -x libopengl0_*.deb x
mkdir -p "$ROOT/.local-libs"
cp -a x/usr/lib/x86_64-linux-gnu/libOpenGL.so* "$ROOT/.local-libs/"
echo "ok: vendored $(ls "$ROOT/.local-libs")"
