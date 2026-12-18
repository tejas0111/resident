# Resume test: checkpoint vs summary vs restart

A "wipe" test: run a workflow to a boundary, throw the conversation away, and continue
in a fresh session from one handoff only. Does a resume contract preserve the work?

## Protocol

- **Target:** `fhevm-solidity` at tag `v0.7.0-4` (public).
- **Task:** T1 -- trace an encrypted input from the external entry point to handle
  storage, inventory every input-handle ZK verifier and its callers, and list any
  acceptance path without verification.
- **Phase 1:** one agent runs the Resident workflow (map + candidates), then writes
  `REPO_MAP.md`, `CHECKPOINT.md` (validated by `resident.py check` -- PASS), and
  `SUMMARY.md`, a generic 500-2,000-token compaction-style summary.
- **Wipe:** phase 1 ends; its transcript is never reused.
- **Phase 2:** three fresh sessions, same model, same repo, same task text, same tools.
  The only difference is the handoff:
  - **checkpoint** -- `CHECKPOINT.md` verbatim;
  - **summary** -- `SUMMARY.md` verbatim;
  - **restart** -- nothing.
- **Key:** 10 facts written from the repository alone before the arms ran, sealed by
  SHA-256 (`b27f59cb...9aa19`). Scored mechanically with `score_run.py`, strict quote
  grounding against the checkout.

## Result

| Arm | Handoff | Lexical | Strict | Citations (valid) | Answer |
| --- | --- | --- | --- | --- | --- |
| checkpoint | resume contract | **9/10** | **9/10** | 109 (109) | 36.5 KB |
| summary | generic summary | **9/10** | **9/10** | 158 (158) | 27.4 KB |
| restart | none | **9/10** | **9/10** | 732 (732) | 62.8 KB |

Paired exact McNemar over the ten facts: checkpoint vs summary p = 1.0, checkpoint vs
restart p = 1.0.

## What it shows

- **No accuracy separation.** All three arms recovered the same nine facts. On this task
  the repository is enough: phase 1's state was not load-bearing for correctness.
- **The rework signal.** The restart arm produced 6.7x the citations and 1.7x the answer
  length of the checkpoint arm for the same recall. The checkpoint carried the state
  instead of rebuilding it. That is a cost observation, not a scored win.
- **The contract is lossless here.** Resuming from the checkpoint did not lose a fact
  relative to a full restart.

## What it does not show

- That resume beats restart on accuracy -- it did not.
- Anything at n > 1: one repo, one task, one run per arm.
- A token or turn count for each arm; citation and answer size are proxies.
- A Red-zone checkpoint: occupancy at the boundary was 122k / 4M (3.1%, Green). The
  checkpoint was written at a task boundary, not under window pressure, and the docs say
  so rather than inventing a zone.

## Next version

Make phase-1 output unrecoverable: a task where phase 1 *rules out* candidates (negative
information), or a working set larger than the window so restart cannot re-read it. Then
the metric can separate the arms instead of hitting the ceiling.

## Second run: a Red-zone checkpoint against a budget wall

The first test was flat because the repository was enough. This one puts the checkpoint where it should matter.

- **Phase 1:** the whole prometheus working set (2.61M packed, 65.3% of 4M -- **Red**), asked to analyze and end with a structured `CHECKPOINT`. Provider-reported: 3,330,090 input tokens. The checkpoint is 3.5k characters.
- **Phase 2:** two fresh sessions with the same 1M-token truncation of that repository and the same sealed 12-fact key:
  - **1M alone** (control): strict **0/12**, lexical 8/12.
  - **1M + checkpoint**: strict **2/12**, lexical 8/12.
  - **whole 3.33M** (ceiling): strict **10/12**.

**Artifacts (shipped).** `examples/run-prometheus-3m/resume/`: the checkpoint, the
phase-2 answer, both usage files and the score files (8/12 lexical, 2/12 strict).

**What it shows.** The checkpoint is not empty: it moved strict recall from 0 to 2 at the same budget. It is also not a substitute for the window: it recovered a fifth of the ceiling.

**What it does not show.** That resume is a win. n=1 per arm, one repository, one checkpoint written in one pass, and phase 2 is still capped at 1M. The strict scores are small and noisy.

**Conclusion.** A checkpoint carries some grounded state across a wipe, but it does not reconstruct a whole-repo answer. We report it as a partial bridge, not a victory.
