# Clean-clone verification

Run on 2026-12-18 in an empty directory, cloning from GitHub (not the working copy).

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
Ran 71 tests in 0.078s
OK

$ make judge
27/27 checks passed, 3 skipped

$ make fetch-checkouts
aiohttp: .checkouts/aiohttp at cd2f26dd9f9d
prometheus: .checkouts/prometheus at e4a0707fa516
fhevm: .checkouts/fhevm at 52d9d144dc7e

$ make judge
37/37 checks passed

$ python3 scripts/resident.py dose . --task "where does pack enforce the repo root?" --dry-run
Coverage only: recall was not measured (no key given).
```

## Mismatches with the README

None. The README says 71 tests; the judge says 27/27 offline (3 skips need the checkouts) and 37/37 with them. The three skips are network-dependent, not failures.
