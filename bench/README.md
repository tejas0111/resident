# The benchmark suite

A scenario is a repository, a task and a sealed answer key. An arm is a context
budget (`whole`, or a token cap such as `200k`). Every live run is one OpenCode session
against SubQ Savant, and its numbers come from that session's provider usage.
Re-scored rows imported from `examples/` are labelled `recorded` and reuse the shipped
answers and usage files instead of a new session.

The point is not a bigger number. It is that every row is a receipt: a session id,
the provider's token count, a packed prompt hash, a sealed key hash, the answer,
and a deterministic score that anyone can recompute.

## Layout

```
bench/
├── scenarios.json      # id, repo checkout, task, key, arms
├── tasks/              # the mission and evidence rules, one per scenario
├── keys/               # sealed answer keys (published after the runs)
├── SEAL.json           # sha256 of each key, written before the first run
├── runs/               # one JSON record + one answer per run (and session info)
├── charts/             # generated SVG
└── SUMMARY.md          # generated table
```

## Protocol

1. **Write the key from the repository alone**, before any model sees the task.
   Each fact is `- FACT: <specific claim> | <path>`, with a short verbatim
   snippet so quote grounding can check it.
2. **Seal it.** `bench.py seal` records the key's sha256 in `SEAL.json`. The hash
   is committed before the run; the key is published after.
3. **Pack once.** `resident.py pack <repo> --task <task> [--max-total-tokens N]`
   produces one Markdown request and a prompt sha256.
4. **One session per run.** `bench.py run` sends the packed request to Savant
   through `opencode run --format json`, keeps the OpenCode session id, and
   exports the session metadata (never the transcript) into the record.
5. **Score the same way for every arm.** `score_run.py` computes lexical recall
   (path + half the claim terms) and strict recall (also needs a grounded
   verbatim quote). `resident.py` checks every `path:line` citation.
6. **Record everything, including failures.** A timeout or an empty answer is a
   row, not a deletion.
7. **Chain the records.** `bench.py ledger` writes a hash-chained ledger over every
   record; `make judge` verifies the chain and that no record changed after it.

## Commands

```bash
python3 scripts/bench.py list                 # scenarios and seal state
python3 scripts/bench.py seal                 # hash keys before any run
python3 scripts/bench.py run --scenario aiohttp-pool --arm whole
python3 scripts/bench.py matrix --arms whole,200k --jobs 2
python3 scripts/bench.py import-recorded      # turn shipped example runs into rows
python3 scripts/bench_charts.py               # SVG + SUMMARY.md
```

## Metrics

- **Lexical recall** -- the cited path appears and at least half of the claim's content
  terms appear. An upper bound.
- **Strict recall** -- the same, plus at least one verbatim quote for that path that is
  grounded in the cited file. The lower bound, and the number the charts lead with.
- **Ceiling** -- the fraction of key fact files that are actually present in that arm's
  packed request. A 0/10 ceiling means the arm could not answer, whatever the model did;
  it separates a model miss from a budget miss.
- **Citations** -- every `path:line` in the answer is checked against the pinned checkout.

The ceiling is not a cap on the score: a model can cite a path it never saw (from prior
knowledge) and still match a key claim. On `aiohttp-pool/200k` the ceiling is 0/10 while
lexical recall is 3/10 -- three plausible paths that were not in the pack -- and strict
recall is 0/10. That gap is why strict leads every chart.

## The oracle arm

`pack --include-from FILE` packs only the files listed in FILE. The suite uses it with a
key's own file list to build a **perfect-retrieval** arm: if the oracle scores high at a
small budget, the budget arm's miss was a selection miss, not a window miss. It is a
diagnostic, not a policy -- a real selector does not get the key.

## What this benchmark does not show

- The keys are written by agents, not by independent maintainers.
- Seal ordering is public only from the commit that added `bench/SEAL.json` onward.
  Runs recorded after it are provably sealed-first; earlier runs in this suite were
  made in the same session before that commit, so their ordering rests on local
  timestamps, not on public history.
- n=1 per cell: one run per scenario and arm.
- The per-request usage in a record is the step sum captured from the run stream;
  OpenCode's session total is stored too and can be about 2x it when a run makes two
  model calls over the same resident prompt. We quote the largest single request.
- A truncated arm is dependency-order truncation, not an optimized retrieval
  agent; it bounds what a budget can see, not what the best retriever could do.
- One model, one provider, one day.

`docs/NEGATIVE-RESULTS.md` keeps the full list.
