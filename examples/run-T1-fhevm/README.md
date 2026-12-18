# Recorded run: T1 input-verification map

- **Date:** 2026-12-16, 19:29-19:56 UTC (27 minutes)
- **Model:** SubQ Savant 1.4, in OpenCode
- **Target:** `fhevm-solidity` at tag `v0.7.0-4` (commit `52d9d14`) -- 168 text files,
  ~781k tokens in the working tree used for the run
- **Method:** the Resident skill -- whole-repo read, repo map with numbered invariants,
  `path:line` citations, explicit inference marking
- **Files:** 156/168 read in full; the generated TS test suites verified structurally;
  `package-lock.json` skipped
- **Source read:** ~270k tokens of ~781k. The generated test files are the bulk of the
  repo and were checked mechanically instead of line by line.
- **Output:** [`answer.md`](answer.md) (202 lines), [`meta.json`](meta.json)
- **Citation check:** 124 unique citations extracted, 87 of them line-anchored
  `path:line`; every line-anchored citation resolves to an existing file and line
  (87/87, 0 invalid).

## What this proves

The workflow runs end to end on a real 781k-token repository: it maps modules, states
invariants with evidence, answers a cross-file question with citations, and separates
verified facts from inferences. The answer also finds the interesting structural fact --
that the proof-verification implementation is not in the snapshot at all -- and says so
instead of guessing.

## What it does not prove

- **Not a full 781k-token read.** ~270k tokens were read in full; the rest were
  structurally verified or skipped. This is a whole-repo *map*, not a demonstration that
  the entire window was saturated.
- **Not a scored benchmark.** No sealed answer key, one run, one repository.
- **Limited by the snapshot.** The working tree used for the run had `lib/FHE.sol`,
  `lib/FheType.sol` and `lib/Impl.sol` deleted (they are tracked in the tag), so the run
  saw 168 text files / ~781.3k tokens and `node_modules/` was absent. The answer's
  "not in the snapshot" statements refer to that working tree. A fresh clone of the tag
  has 171 text files / ~865.6k tokens; on it the same coverage command gives resident
  100%, 200k 23.1%, top-k 1.6%, rag-iter 23.1% (k=400: 57.0% at a 493.2k payload). Both
  are honest -- they are different snapshots -- and the deepest ZKPoK logic still lives
  in `@fhevm/core-contracts`, which neither snapshot contains.

Treat it as a recorded workflow run, not as a measured win.
