# Tour

The tour runs the real Resident workflow end to end on the bundled
`calibration/fixture-02` billing service and prints, for every stage, what it
proves and where its artifact is. Every stage shells out to
`python3 scripts/resident.py ...` -- nothing is reimplemented and no output is
faked.

```
python3 scripts/tour.py
```

Artifacts go to `/data/tmp/resident-tour` (created fresh on every run); pass
`--out DIR` to put them elsewhere. The tour refuses a `--out` inside the
repository. It exits non-zero if any stage fails, and the last line is the
summary:

```
13/13 stages passed in 0.9s
```

## Stages

| # | Stage | What it proves | Artifact (under the tour dir) |
| --- | --- | --- | --- |
| 1 | `manifest` | inventories the fixture at the 4M window: file count, token estimate, zone | `manifest/manifest.json` |
| 2 | `pack` | packs the whole fixture as one request with `--line-numbers`, and writes a prefix receipt | `pack/pack.md` |
| 3 | `map` | derives a `REPO_MAP.md` skeleton (modules, entry points, invariants, hotspots) | `map/REPO_MAP.md` |
| 4 | `zone` | places the packed request's token count in a zone and reports headroom | `zone/zone.txt` |
| 5 | `check` | a generated checkpoint with every resume field validates (occupancy parses) | `check/checkpoint.md` |
| 6 | `split` | splits the fixture into 2 balanced parts whose union is exactly the manifest's file set | `split/part-01.txt` |
| 7 | `fork` | forks the pack into 2 verifier prompts sharing one byte-identical prefix | `fork/FORK.json` |
| 8 | `fork-plan` | partitions the checkpoint's 3 invariants into 2 independent verifier briefs | `fork-plan/verifier-01.md` |
| 9 | `drift` | the pack receipt matches the live tree immediately after packing | `drift/drift.txt` |
| 10 | `seam` | per-claim analysis of the stored answer: what no proper split can see | `seam/seam.txt` |
| 11 | `verify` | resolves the stored answer's `path:line` citations against the fixture | `verify/verify.txt` |
| 12 | `report` | builds the judge-facing report card for the fixture | `report/report.md` |
| 13 | `dose` | plans 5 context budgets for one task with `--dry-run` (no model call) | `dose/dose.json` |

Each stage directory also keeps the full CLI output (`*.log`, or the artifact
itself when the artifact is text), so a failing stage can be read after the
fact.

## Offline and deterministic

- No network and no API key: `pack`, `seam`, `verify`, `report` and `dose`
  (`--dry-run`) are all local, and nothing is fetched.
- The fixture is bundled in the repository.
- The same inputs produce the same artifacts; only the elapsed time in the
  final line varies. (`report` and `dose` embed the resolved fixture path.)

## Note on stage 11

`calibration/runs/fixture-02-resident/answer.md` mixes path styles: most of its
citations are `billing/...`, but five are bare module names (`api.py:12`,
`payments.py:10`, ...) that do not resolve from `calibration/fixture-02`. So
`verify` currently reports `checked 36 citations: 31 ok, 5 bad` and exits `1`.
The tour treats a completed citation verdict (exit `0` or `1`, with the summary
line) as the stage passing, and fails only when `verify` errors (exit `2`) or
prints no summary. The five bad citations are the answer's, not the tool's.

## Tests

```
python3 scripts/test_tour.py
```

Stdlib `unittest`: runs the tour in-process and through the CLI into temporary
directories, asserts exit `0`, the `N/N stages passed` line, and that the
artifact files exist. It never writes inside the repository.
