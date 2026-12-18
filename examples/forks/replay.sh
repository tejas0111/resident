#!/usr/bin/env bash
# Rebuild examples/forks and its matrix from the repo root.
# Usage: examples/forks/replay.sh
set -euo pipefail
cd "$(dirname "$0")/../.."

# 1. Pack calibration/fixture-02 once (small window, line numbers for path:line citations).
python3 scripts/resident.py pack calibration/fixture-02 \
  --task "$(cat calibration/fixture-02/README.md)" \
  --window 8000 --line-numbers \
  --receipt examples/forks/PACK.receipt.json \
  --out examples/forks/PACK.md

# 2. Fork three verifier prompts that share one byte-identical prefix.
python3 scripts/resident.py fork examples/forks/PACK.md --roles 3 --out examples/forks

# 3. Play the three verifiers with deterministic checks and write their verdicts.
python3 examples/forks/write_verdicts.py

# 4. Merge the verdicts (fork-merge exits 1 on the expected conflict) and record the gap.
python3 examples/forks/merge_matrix.py
