# Proof

What this entry claims, what backs each claim, and how to check it. Status vocabulary is
defined in [`docs/CLAIMS.md`](docs/CLAIMS.md); how to run everything is in
[`REPRO.md`](REPRO.md).

```mermaid
flowchart LR
    P[pack<br/>1.31M tokens] --> H[prompt sha256]
    P --> S[Savant<br/>one request]
    S --> A[answer<br/>89 citations]
    A --> V[verify<br/>89/89 valid]
    A --> K[sealed key<br/>15/16 strict]
    S --> U[provider usage<br/>1,371,199 input]
```

## The three questions

### 1. What was fed to Savant in one request?

A whole aiohttp checkout at `cd2f26d`: **556 text files, one 5.0 MB prompt, ~1.31M
estimated tokens**, `sha256 5b269199...bd6e2`. The provider reported **1,371,199 input
tokens** for that single request on 2026-12-18T06:27Z.

- Artifacts: [`examples/run-aiohttp-1m/`](examples/run-aiohttp-1m/) (`meta.json`,
  `session.json`, `prompt.sha256`, `pack.log`, `answer.md`, `verify.json`, score files).
- Reproduce the prompt: `bash examples/run-aiohttp-1m/repro.sh`.
- Window arithmetic: the same request is **137.1% of a 1M window** (Black) and **34.3% of
  a 4M window** (Green). A 1M model cannot accept it.
- Near-window: [`examples/run-prometheus-3m/`](examples/run-prometheus-3m/) -- 856 files,
  provider-reported **3,330,001 input tokens** (83.3% of 4M), 143/143 citations valid,
  and **10/12** against a sealed 12-fact key.
- Largest recorded request: **3,841,033 provider input tokens** (91.6% of the 4.19M
  window) on the TSDB scenario, from a 12.15 MB prompt sent through stdin. It scored
  **9/10 lexical, 2/10 strict** -- see [`bench/`](bench/).

### 2. What breaks when you split?

- Coverage on a real 781k-token repo: top-k retrieval **1.8%**, a 200k window **25.6%**,
  the 4M window **100%**; iterative retrieval at the same 200k budget **25.5%**.
- At `k=400` retrieval reaches 65% -- with a 507.5k payload no 200k window can hold.
- Seam test ([`docs/SEAM-TEST.md`](docs/SEAM-TEST.md)): in the recorded answer, at four
  balanced parts, **10/10 cross-file claims are straddled** and **6/6 exhaustive or
  negative claims are unprovable from any proper slice** -- merging cannot recover them.
- Same task and key, four conditions ([`docs/SPLIT-TEST.md`](docs/SPLIT-TEST.md)),
  strict (lexical): whole repo **15/16** (15/16), 200k truncation **3/16** (9/16),
  iterative retrieval **0/16** (10/16), top-k **0/16** (3/16). Strict is the lower bound,
  lexical the upper bound.

### 3. Someone actually using it?

- The OpenCode integration ships as one skill and four commands:
  [`integrations/opencode/`](integrations/opencode/) (`/resident-map`,
  `/resident-checkpoint`, `/resident-verify`).
- Recorded runs: [`examples/run-aiohttp-1m/`](examples/run-aiohttp-1m/) (Savant answer,
  sealed-key scored) and [`examples/run-T1-fhevm/`](examples/run-T1-fhevm/) (whole-repo
  audit, 87/87 citations).
- A recorded terminal session: [`examples/session-2026-12-18/`](examples/session-2026-12-18/)
  (author-run, replayable).
- A real two-phase OpenCode + Savant session:
  [`examples/session-savant-2026-12-18/`](examples/session-savant-2026-12-18/) -- map,
  validated checkpoint, wipe, resume from the checkpoint only. Author-run; a screen
  recording and an external user are still **pending**.

## The claim ladder

| # | Claim | Artifact | Check | Status |
| --- | --- | --- | --- | --- |
| 1 | One request carried 1.37M input tokens | `examples/run-aiohttp-1m/meta.json`, `session.json` | `make judge` asserts it | supported |
| 2 | The packed prompt is reproducible | `prompt.sha256` + `repro.sh` | `bash examples/run-aiohttp-1m/repro.sh` | supported |
| 3 | The answer is citation-grounded | `answer.md`, `verify.json` | `AIOHTTP_ROOT=... make judge` | supported |
| 4 | Sealed-key recall 15/16 strict, twice | `key.md`, `key-b.md`, score files | `make judge` re-scores the four arms and both keys | supported |
| 5 | 781k coverage 1.8 / 25.6 / 100 | `docs/WHY-LONG-CONTEXT.md` | `run_eval.py` | supported |
| 6 | Calibration 6/6 vs 4/6, 9/9 vs 7/9 | `calibration/` | `make judge` | supported |
| 7 | 88 tests, `make judge` green | `scripts/` | `make test`, `make judge` | supported |
| 8 | Resume contract preserves the work | `docs/RESUME-TEST.md` | first run 9/10 in all three arms; at a budget wall 1M alone 0/12 -> 2/12 with checkpoint (whole 10/12) | partial |
| 9 | Pre-registered run 13/14 | `docs/EVALUATION.md` | no key/answer/score shipped | unsupported |
| 10 | Near-window request: 3.33M input tokens, 10/12 strict | `examples/run-prometheus-3m/meta.json`, `session.json`, `key.md` | `make judge` asserts it | supported |
| 11 | Benchmark suite: every run is one recorded OpenCode session with a key sealed before it | `bench/`, `bench/SEAL.json` | `python3 scripts/bench_charts.py`; `make judge` checks the seals | supported |
| 12 | Bench receipts beyond the seal: committed packed prompts and a blind second key | `bench/proofs/`, `bench/keys/fhevm-acl.key-b.md` | `make judge` re-hashes the prompts; the second key scores 10/10 on the existing answer | supported |
| 13 | Oracle retrieval (key files only): fhevm 10/10, TSDB 8/10 strict | `bench/oracle/` | `bench/runs/*-oracle.whole.json`: 111,859 and 172,180 provider tokens | supported |

## What we do not claim

- No general superiority over retrieval: the scored comparisons are n=1 on one repo.
- No 4M-token run: the largest recorded request is 3,841,033 provider tokens (91.6% of
  the 4.19M window), and it scored 2/10 strict on its sealed key.
- No user base, no reach, no prize.
- 100% coverage is a ceiling on correctness, not correctness.

Every negative result and correction is listed in [`docs/NEGATIVE-RESULTS.md`](docs/NEGATIVE-RESULTS.md).

## Falsifiers

- `bash examples/run-aiohttp-1m/repro.sh` printing a different hash.
- `make judge` failing on any calibration cell.
- `AIOHTTP_ROOT=... make judge` finding a bad citation.
- The 200k arm matching the whole-repo score on the sealed key (then the split
  comparison would not support the entry).
