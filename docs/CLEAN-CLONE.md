# Clean-clone verification

Run on 2026-12-18 in an empty directory, cloning from GitHub (not the working copy), at
commit `ecc9b91`.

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
Ran 88 tests in 0.098s
OK

$ make judge
30/30 checks passed, 3 skipped

$ make fetch-checkouts
aiohttp: .checkouts/aiohttp at cd2f26dd9f9d
prometheus: .checkouts/prometheus at e4a0707fa516
fhevm: .checkouts/fhevm at 52d9d144dc7e

$ make judge
40/40 checks passed

$ python3 scripts/resident.py dose . --task "where does pack enforce the repo root?" --dry-run
| Budget | Files | ~Tokens | Coverage | Est. input | Est. cost |
| 100.0k | 66 | 100.0k | 18.8% | 101.7k | $0.010 |
| 200.0k | 96 | 200.0k | 37.5% | 202.6k | $0.020 |
| 400.0k | 249 | 400.0k | 75.1% | 406.8k | $0.041 |
| 532.9k | 274 | 532.9k | 100.0% | 540.3k | $0.054 |
```

## Mismatches with the README

None. The README says 88 tests; the judge says 30/30 offline (three skips need the
checkouts) and 40/40 with them. The skips are network-dependent, not failures.
