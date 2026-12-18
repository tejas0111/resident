---
description: Run the sealed-key benchmark suite
---

Use the Resident benchmark harness in this repository.

1. Read `bench/scenarios.json` and `bench/README.md`.
2. If a key is unsealed, run `python3 scripts/bench.py seal` first.
3. Run one scenario or the whole matrix:
   - `python3 scripts/bench.py run --scenario <id> --arm <arm>`
   - `python3 scripts/bench.py matrix --arms whole --jobs 2`
4. Regenerate the charts with `python3 scripts/bench_charts.py`.
5. Report the strict and lexical recall, the provider input tokens, the OpenCode
   session id and the citation check for every run. Never report an estimate as
   provider usage, and never drop a failed run from the table.

Arguments: `$ARGUMENTS` (optional scenario id and arm).
