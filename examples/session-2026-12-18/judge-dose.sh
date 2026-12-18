#!/usr/bin/env bash
# The 60-second judge path, recorded: every check, then a dose dry run.
set -euo pipefail
cd "$(dirname "$0")/../.."
make judge
echo
python3 scripts/resident.py dose . --task "where does pack enforce the repo root?" --budgets 100k,200k,whole --dry-run
