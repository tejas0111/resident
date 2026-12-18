# Reproduce

Everything a judge can run, in order. Python 3.10+ and git; no key, no network except the
optional clones.

```bash
git clone https://github.com/tejas0111/resident && cd resident

make test          # 78 tests, stdlib only
make judge         # every number that must agree: 35/35, 3 skipped
```

The skipped rows are the citation checks, which need a checkout of the recorded targets:

```bash
# the aiohttp run (pinned in examples/run-aiohttp-1m/meta.json)
AIOHTTP_ROOT=/path/to/aiohttp-at-cd2f26d make judge

# the 781k FHEVM run (tag v0.7.0-4)
FHEVM_ROOT=/path/to/fhevm-solidity make judge

# both
AIOHTTP_ROOT=... FHEVM_ROOT=... make judge      # 38/38 checks passed
```

What `make judge` checks: the test suite and its count, all eight calibration cells
against their sealed keys, the paired McNemar test, every test count written in the prose,
the manifest, the >1M receipt (provider usage and prompt hash), and -- when a checkout is
given -- every line-anchored citation in both recorded answers.

## Rebuild the >1M prompt

```bash
bash examples/run-aiohttp-1m/repro.sh
# ... MATCH: reproduces the recorded request
```

It clones aiohttp, checks out `cd2f26d`, packs the working set with
`examples/run-aiohttp-1m/task.md`, and compares the SHA-256 with the recorded
`5b269199...bd6e2`.

## The benchmark

No model call is needed to re-check a score: every key, answer and record is committed,
and the scorer is deterministic.

```bash
make bench-recorded   # import the shipped example runs into bench/runs
make bench-charts     # regenerate the SVGs, SUMMARY.md and bench/report.html
python3 scripts/bench.py list

# a live run (needs OpenCode + SubQ Savant access; the key must be sealed first)
python3 scripts/bench.py seal
python3 scripts/bench.py run --scenario aiohttp-pool --arm whole
```

## Expected output

```
$ make test
Ran 78 tests ... OK

$ make judge
[PASS] test suite                               78 tests, exit 0
[PASS] calibration: fixture-01 resident         6/6 (expected 6/6)
...
[SKIP] aiohttp citations                        set AIOHTTP_ROOT to an aiohttp checkout
[SKIP] citation verify                          set FHEVM_ROOT to a fhevm-solidity checkout
35/35 checks passed, 3 skipped
```

## Troubleshooting

- **Different file count for fhevm-solidity.** A fresh clone of `v0.7.0-4` has 171 text
  files; the recorded run's working tree had `lib/*.sol` deleted and saw 168. The run
  README states both; citations resolve in either.
- **`aiohttp citations` fails.** Check that the checkout is at `cd2f26d` and unmodified.
- **No network.** `make test` and `make judge` work offline; only the clones need network.
