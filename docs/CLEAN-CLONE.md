# Clean-clone verification

Run on 2026-12-18 in an empty directory, cloning from GitHub (not the working copy), at
commit `9121170`. The commits after it change documentation and chart styling only, not
the scripts or tests.

- Environment: Linux, Python 3.13.5 (`uname -srm` and `python3 --version` are in the raw capture).
- Raw capture: [`clean-clone-output.txt`](clean-clone-output.txt) (every command and its full output).

```bash
git clone https://github.com/tejas0111/resident && cd resident
make test
make judge
make fetch-checkouts && make judge
python3 scripts/resident.py dose . --task "where does pack enforce the repo root?" --dry-run
```

## Exact summary lines

```
$ make test
Ran 78 tests in 0.076s
OK

$ make judge
28/28 checks passed, 3 skipped

$ make fetch-checkouts
aiohttp: .checkouts/aiohttp at cd2f26dd9f9d
prometheus: .checkouts/prometheus at e4a0707fa516
fhevm: .checkouts/fhevm at 52d9d144dc7e

$ make judge
38/38 checks passed

$ python3 scripts/resident.py dose . --task "where does pack enforce the repo root?" --dry-run
| Budget | Files | ~Tokens | Coverage | Est. input | Est. cost |
| 100.0k | 64 | 100.0k | 22.9% | 101.8k | $0.010 |
| 200.0k | 123 | 200.0k | 45.9% | 203.3k | $0.020 |
| 400.0k | 233 | 399.6k | 91.6% | 406.1k | $0.041 |
```

## Mismatches with the README

None. The README says 78 tests; the judge says 28/28 offline (three skips need the
checkouts) and 38/38 with them. The skips are network-dependent, not failures.
