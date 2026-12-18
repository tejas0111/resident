#!/usr/bin/env bash
# A real end-to-end session with the shipped CLI, recorded as a terminal typescript.
#   bash examples/session-2026-12-18/session.sh
# Everything runs locally on the shipped calibration fixture; no model, no key, no network.
set -euo pipefail
REPO=$(cd "$(dirname "$0")/../.." && pwd)
WORK=${WORK:-/data/tmp/opencode/session-demo}
case "$WORK" in
  /tmp/*|/data/tmp/*) ;;
  *) echo "refusing to clean WORK=$WORK" >&2; exit 1 ;;
esac
rm -rf "$WORK"; mkdir -p "$WORK"; cd "$WORK"
R="python3 $REPO/scripts/resident.py"
TARGET="$REPO/calibration/fixture-02"
TASK="Where is a refund accepted without checking that the payment succeeded?"

echo "\$ resident init ."
$R init . | head -3
echo
echo "\$ resident manifest \$TARGET --window 4000000"
$R manifest "$TARGET" --window 4000000 | head -6
echo
echo "\$ resident map \$TARGET --out REPO_MAP.md"
$R map "$TARGET" --out REPO_MAP.md
echo
echo "\$ resident pack \$TARGET --task \"...\" --out request.md --cache-order --receipt request.receipt.json"
$R pack "$TARGET" --task "$TASK" --out request.md --cache-order --receipt request.receipt.json
echo
echo "\$ resident prefix --receipt request.receipt.json"
$R prefix --receipt request.receipt.json
echo
echo "\$ resident check CHECKPOINT.md --window 4000000"
cp "$REPO/examples/checkpoint-example.md" CHECKPOINT.md
$R check CHECKPOINT.md --window 4000000 | tail -4
echo
echo "\$ resident verify demo-answer.md --root \$TARGET   # one bad citation"
printf 'The refund path is `billing/refunds.py:10`.\\nA second claim cites `billing/nope.py:3`.\\n' > demo-answer.md
$R verify demo-answer.md --root "$TARGET" || echo "exit=$? (the gate refused)"
echo
echo "\$ edit: drop the bad citation, verify again"
printf 'The refund path is `billing/refunds.py:10`.\\n' > demo-answer.md
$R verify demo-answer.md --root "$TARGET"
echo
echo "\$ resident report \$TARGET --task \"...\" --answer demo-answer.md"
$R report "$TARGET" --task "$TASK" --answer demo-answer.md | head -24
