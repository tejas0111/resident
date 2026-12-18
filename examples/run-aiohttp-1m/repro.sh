#!/usr/bin/env bash
# Re-pack the aiohttp run and check the prompt hash byte for byte.
# Needs network for the first clone. Usage: bash repro.sh [checkout-dir] [out-file]
set -euo pipefail
HERE=$(cd "$(dirname "$0")" && pwd)
SKILL=$(cd "$HERE/../.." && pwd)
DIR=${1:-/data/tmp/aiohttp-repro}
OUT=${2:-${TMPDIR:-/tmp}/resident-aiohttp-prompt.md}   # never inside the checkout: it would pack itself
SHA=5b26919931225c9ff0f0bf33f09aa4dcaf9886d1e3a236da67bbe35e777bd6e2
COMMIT=cd2f26dd9f9d6faed3095d5ed3220a1ae5d8d92c

if [ ! -d "$DIR/.git" ]; then
  git clone -q https://github.com/aio-libs/aiohttp "$DIR"
fi
git -C "$DIR" checkout -q "$COMMIT"

mkdir -p "$(dirname "$OUT")"
python3 "$SKILL/scripts/resident.py" pack "$DIR" \
  --task "$(cat "$HERE/task.md")" --window 4000000 --out "$OUT" 2>"$OUT.log"
cat "$OUT.log"

GOT=$(sha256sum "$OUT" | cut -d' ' -f1)
echo "prompt sha256: $GOT"
if [ "$GOT" = "$SHA" ]; then
  echo "MATCH: reproduces the recorded request"
else
  echo "MISMATCH: expected $SHA" >&2
  exit 1
fi
