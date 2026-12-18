# Anti-patterns

Each entry: symptom, why it hurts, fix.

## 1. RAG-first reflex

**Symptom:** chunking and embedding a repo that fits in the window.
**Why:** retrieval decides what you never see. Cross-file bugs live in what was not retrieved.
**Fix:** `manifest` first. If it fits, load it.

## 2. Summary-as-truth

**Symptom:** editing code from a compacted summary instead of the file.
**Why:** summaries drop exactly the detail that breaks the edit -- a key name, an off-by-one, a guard clause.
**Fix:** summaries are indexes. Re-read `path:line` before changing it.

## 3. Context dieting on a huge window

**Symptom:** aggressive truncation on a 1M+ model "to be safe".
**Why:** you pay the coordination cost of scarcity for no benefit.
**Fix:** spend the window. Checkpoint for durability, not for space.

## 4. Transcript hoarding

**Symptom:** the checkpoint is a log of everything that happened.
**Why:** it is unreadable, and the next agent re-reads the transcript instead of resuming.
**Fix:** checkpoint = mission, state, decisions, invariants, evidence, open, next.

## 5. Map drift

**Symptom:** the map says `src/auth.py` owns tokens; the code moved it to `src/claims.py`.
**Why:** every later decision inherits the stale fact.
**Fix:** update the map after every batch of edits; re-validate on resume.

## 6. Verifier blindness

**Symptom:** the verifier reads only the diff and approves.
**Why:** the diff can be locally correct and globally wrong.
**Fix:** verifier reads the touched files and their callers, and checks each invariant.

## 7. Premature multi-agent

**Symptom:** four agents, no shared map, duplicated reads, contradictory conclusions.
**Why:** coordination cost without independence.
**Fix:** one agent until the map is stable; split only for disjoint writers or independent verifiers.

## 8. Cache churn

**Symptom:** every turn reorders or re-summarizes the resident set.
**Why:** the provider cache misses and you pay full price for the same tokens again.
**Fix:** stable prefix, append-only, task last.

## 9. One giant edit

**Symptom:** a 40-file diff before any test runs.
**Why:** when it fails you cannot localize the failure.
**Fix:** small coherent batches, verify after each.

## 10. Checkpoint theater

**Symptom:** every field filled, `Next:` says "continue".
**Why:** it is not a resume contract.
**Fix:** exactly one concrete next action with a file and a command.

## 11. Re-reading the resident set

**Symptom:** loading a file that is already in the window.
**Why:** wasted tokens and a noisy ledger.
**Fix:** keep the resident-set list; check it before loading.

## 12. Evicting corrections

**Symptom:** the user's "do not touch the billing module" vanished at compaction.
**Why:** the one thing the repo cannot tell you is gone.
**Fix:** corrections are truth. Never evict truth.
