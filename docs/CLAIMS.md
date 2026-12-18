# Claims ledger

Every headline number, the artifact behind it, and how a judge can check it.

Status: **supported** = reproduced from this repo; **self-reported** = an artifact asserts
it but it cannot be independently checked here; **unsupported** = no artifact shipped;
**estimate** = a planning number, not a measurement; **sealed-key** = scored against a key
withheld from the repo, with the per-fact score file shipped; **not discriminating** = the
artifact exists but the result does not separate the conditions.

Rule: an unsupported row is a claim, not a result. Label it in the README or remove it.

| Claim | Where it appears | Artifact / how to check | Status |
| --- | --- | --- | --- |
| >1M-token single request, aiohttp 1.30M | README, `examples/run-aiohttp-1m/` | provider usage in `meta.json`: **1,371,199 input tokens**; prompt sha256 and pack command; 89/89 citations verified | supported |
| Resume at a budget wall: 1M alone 0/12 strict, 1M + checkpoint 2/12, whole 3.33M 10/12 | `docs/RESUME-TEST.md` | one prometheus run, sealed key, n=1 | partial |
| Resume test: checkpoint / summary / restart all 9/10 (ceiling), citations 109 / 158 / 732 | `docs/RESUME-TEST.md` | three fresh sessions, sealed 10-fact key; no accuracy separation, n=1 | not discriminating |
| Near-window single request, prometheus: 3,330,001 input tokens, 143/143 citations, 10/12 strict | README, `examples/run-prometheus-3m/` | provider usage in `meta.json`/`session.json`; prompt sha256; sealed 12-fact key published at `key.md` | supported |
| Sealed-key recall on that run: 15/16 lexical and strict | `examples/run-aiohttp-1m/README.md` | 16-fact key sealed by sha256 before the run; key shipped at `examples/run-aiohttp-1m/key.md` | supported |
| Second independent key for the same answer: 15/16 strict | `examples/run-aiohttp-1m/key-b.md` | written by an agent that never saw key A or any answer | supported |
| Split comparison, same key: whole 15/16 strict vs 200k 3/16, rag-iter 0/16, top-k 0/16 | `docs/SPLIT-TEST.md` | four arms, one task, one key, per-fact table shipped | supported |
| Fix localization: 4/4 sealed constructs on a real aiohttp fix, RED at parent -> GREEN at fix | `examples/fixbench/` | ground truth sealed by sha256 before the run; repro executable | supported (n=1) |
| Second-repo split: prometheus whole 3.33M 10/12 vs 200k and 1M 0/12 strict; 11/12 key files start after 1.84M | `examples/run-prometheus-3m/` | dependency-order truncation; one arm each, n=1 | supported |
| 781k-token repo: retrieval 1.8% · 200k window 25.6% · 4M window 100% | README, `docs/WHY-LONG-CONTEXT.md` | `run_eval.py --repo <fhevm@v0.7.0-4> --task tasks/T1.md --budget 200000` (reproduced exactly) | supported |
| Iterative retrieval at the same 200k budget: 25.5% | README, `docs/WHY-LONG-CONTEXT.md` | same command, `rag-iter` row (reproduced 25.6%; 0.1 rounding) | supported |
| At k=400 retrieval reaches 65.0% with a 507.5k payload | `docs/WHY-LONG-CONTEXT.md` | same command with `--k 400 --budget 4000000` (reproduced 64.9% / 507.4k) | supported |
| Calibration fixture-01: resident 6/6 · rag-iter 4/6 | README | `score_run.py --key calibration/keys/fixture-01.md --answer calibration/runs/...` | supported |
| Calibration fixture-02: resident 9/9 · rag-iter 7/9; strict 6/9 vs 4/9 | README, `docs/EVALUATION.md` | same with fixture-02, `--strict-quotes --root calibration/fixture-02` | supported |
| Recorded run: 156/168 files read in full | README, `examples/run-T1-fhevm/README.md` | `meta.json` only; no per-file read log. The run README says ~270k of 781k tokens were read | self-reported |
| Recorded run: 87/87 line-anchored citations valid | README | `resident.py verify examples/run-T1-fhevm/answer.md --root <fhevm@v0.7.0-4>` (124 unique citations, 87 line-anchored) | supported |
| Pre-registered run: 13/14 lexical · 13/14 strict | README, `docs/EVALUATION.md` | no key, answer, score or dated ordering is shipped | unsupported |
| Test suite: 79 tests | README | `python3 scripts/test_resident.py` | supported |
| Demo durations: 83s workflow cut · 91.5s brand film · 61s project film | `demo/README.md` | scripted durations; rendered files are not committed | estimate |
| Token counts throughout the CLI | `docs/ARCHITECTURE.md` | `estimate_tokens` = characters / 4; planning only, never a billing number | estimate |
| Multi-scenario benchmark records | README, `bench/` | one JSON per run with the prompt sha256, the key sha256, the OpenCode session id, provider usage, the answer and the deterministic score; `make judge` re-checks every sealed key hash | supported |
| TSDB scenario: 3,841,033 provider input tokens (91.6% of the 4.19M window) | README, `bench/SUMMARY.md` | `bench/runs/prometheus-tsdb.whole.json`; regenerate with `python3 scripts/bench_charts.py` | supported (n=1) |
| TSDB scenario: 2/10 strict vs 9/10 lexical | `bench/SUMMARY.md` | the answer cites 40/40 paths but few quotes are grounded near the cited range; strict requires that | supported -- a limit, not a win |
| Line-numbered pack: 0/10 -> 10/10 strict on the decrypt task | README, `bench/SUMMARY.md` | `bench/runs/fhevm-decrypt.whole.json` vs `fhevm-decrypt-ln.whole.json`: same task, key, repo and model; the pack adds line numbers (+11% tokens); 98/98 citations | supported (n=1) |
| Blind second key on fhevm-acl: 10/10 lexical and 10/10 strict | `bench/keys/fhevm-acl.key-b.md` | `bench/runs/fhevm-acl.whole.json` field `key_b`; written without seeing key A or any answer -- after the run, so content independence only | supported |
| Packed prompts committed: 2 requests, gzipped, hash-checked | `bench/proofs/` | `make judge` decompresses each and compares its sha256 with the run record | supported |
| Seal ordering: annotated tag on the seal commit | tag `bench-seal-2026-12-18` | `git tag -n1`; pushed to origin | supported from that commit onward |
| Oracle-retrieval arm: fhevm 10/10 strict at 111,859 provider tokens; TSDB 8/10 strict at 172,180 | README, `bench/SUMMARY.md` | `bench/runs/fhevm-acl-oracle.whole.json`, `prometheus-tsdb-oracle.whole.json`; the pack is built with `--include-from` the key's own file list | supported (n=1) |
| Bench record ledger: 22 records, hash chain verified | `bench/LEDGER.jsonl` | `make judge` recomputes the chain and every record hash | supported |
