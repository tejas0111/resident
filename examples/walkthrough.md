# Walkthrough: the first ten minutes

Real commands, real output from this repository.

## 1. Size a repository

I ran the manifest against a real FHEVM Solidity repo on this machine. The full output
is in [`manifest-sample.md`](manifest-sample.md); the verdict:

```
- Files: 168 text files (42 skipped)
- Size: 3.13 MB, ~781.3k tokens
- Window: 4.00M tokens -> 19.5% (Green)
- Policy: Load freely. Explore; the window is not the constraint yet.
```

781k tokens is a fifth of the window. There is no reason to chunk this repo. Load it,
map it, work on it.

The directory table also tells you where the weight is: `test/` is 56% of the tokens,
`codegen/` 11%. If you were in selective mode, you would load `test/` only for the areas
you touch.

## 2. Watch the budget

As the run grows, occupancy moves. Two real checks:

```
$ python3 scripts/resident.py zone --tokens 2700000 --window 4000000
Occupancy: 2.70M / 4.00M (67.5%)
Zone:      Red
Policy:    Write a checkpoint now. Evict tool noise only; keep source, corrections, invariants.
Headroom:  1.30M tokens

$ python3 scripts/resident.py zone --tokens 3500000 --window 4000000
Occupancy: 3.50M / 4.00M (87.5%)
Zone:      Black
Policy:    No new source. Finish the current edit, checkpoint, then re-hydrate deliberately.
Headroom:  500.0k tokens
```

Red means write the checkpoint. Black means stop loading source. The policy is the point:
at 87.5% you still have 500k tokens, and you will waste all of them if you load one more
module before checkpointing.

## 3. Map and split

The map is a skeleton the agent fills; the split is how verifier forks get disjoint work.

```bash
$ python3 scripts/resident.py map /data/workspace/fhevm-solidity --out /data/tmp/fhevm-map.md
wrote /data/tmp/fhevm-map.md

$ python3 scripts/resident.py split /data/workspace/fhevm-solidity --parts 3
part 01:   55 files  ~260.4k tokens  (33.3%)
part 02:   57 files  ~260.4k tokens  (33.3%)
part 03:   56 files  ~260.4k tokens  (33.3%)
```

Three verifier forks, each balanced by token weight, each with a file list to load.

## 4. Pack one request

```bash
python3 scripts/resident.py pack assets \
  --task "Which checkpoint fields are required by resident check?" \
  --out prompt.md --window 4000000
# packed 3 files, ~786 tokens (0.0% of window, Green) -> prompt.md
```

The output is a single Markdown request: mission, operating rules, working-set stats,
the repository map, every file in a safe fence, and an output contract. The sample is in
[`packed-prompt-sample.md`](packed-prompt-sample.md).

On a real repo this is the command that turns 1,412 files into one Savant request.

## 4. Validate a checkpoint

```bash
python3 scripts/resident.py check examples/checkpoint-example.md
```

```
Checkpoint: examples/checkpoint-example.md
Occupancy:  2.70M / 4.00M (67.5%) -> Red
Policy:     Write a checkpoint now. Evict tool noise only; keep source, corrections, invariants.
[x] MISSION
[x] OCCUPANCY
[x] RESIDENT SET
[x] DECISIONS
[x] INVARIANTS
[x] EVIDENCE
[x] OPEN
[x] NEXT
PASS: checkpoint has every resume field.
```

If `NEXT` is missing, the checkpoint is a diary, not a resume contract, and the tool
says so.

## 5. Resume

A fresh agent gets: the repo, the map, the checkpoint. It reads `Next`, re-validates the
map with `git status`, loads the files named in `Next`, and continues. No transcript.

That is the whole loop: **size, load, map, act, verify, checkpoint, resume.**
