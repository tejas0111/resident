# Negative results and retractions

Every experiment that did not come out as hoped, in one place, with what it means. A
judge should not have to discover these in the footnotes.

| # | Result | What we expected | What happened | What it means |
| --- | --- | --- | --- | --- |
| 1 | **Resume test** ([`RESUME-TEST.md`](RESUME-TEST.md)) | The checkpoint arm would preserve more than a generic summary or a restart | All three arms scored **9/10** on a sealed key (p=1.0). The restart arm produced 6.7x the citations for the same recall | The resume contract is lossless here, not shown superior. We do not claim an accuracy gain from resume |
| 2 | **Dose curve** ([`SPLIT-TEST.md`](SPLIT-TEST.md)) | Strict recall keeps rising toward 4M | 0/16 at 100k, 3/16 at 200k, 13/16 at 400k, **15/16 at 700k, 1M and 1.37M** | The task saturates around 700k. The 1.37M request cannot fit a 1M window, but its answer does not need every token. We say "threshold", not "needs 4M" |
| 3 | **Pre-registered 13/14 run** ([`EVALUATION.md`](EVALUATION.md)) | A sealed-key result we could point at | No key, answer, score or dated ordering was shipped | Treated as **unsupported**: it is not in the README table, and [`CLAIMS.md`](CLAIMS.md) says so |
| 4 | **781k snapshot** ([`../examples/run-T1-fhevm/README.md`](../examples/run-T1-fhevm/README.md)) | Numbers reproducible from the public tag | The run's working tree had `lib/*.sol` deleted: 168 files / 781k tokens. A fresh clone is 171 files / 865.6k and gives 1.6 / 23.1 / 100 / 23.1 instead of 1.8 / 25.6 / 100 / 25.5 | Direction holds; exact coverage numbers are snapshot-specific. Both are stated |
| 1.37M | **Token estimate vs provider** ([`../examples/run-prometheus-3m/`](../examples/run-prometheus-3m/)) | `chars/4` is a planning estimate | aiohttp: 1.31M estimated vs 1,371,199 provider (within 5%). prometheus: 2.61M estimated vs 3,330,001 provider (**27% low**) | We report the provider number as usage and the estimate only as planning |
| 6 | **`k=400` coverage** ([`WHY-LONG-CONTEXT.md`](WHY-LONG-CONTEXT.md)) | 65% at k=400 | Reproduces only with a 4M budget; the default 200k budget caps the payload and gives ~23% | The 65% row is a statement about a 4M budget, and the doc now says so |
| 7 | **Every scored cell is n=1** | -- | One repository, one task, one run per condition; keys were written by agents | No statistical claim is made. The paired tests are reported as descriptive |
| 8 | **No external user** | -- | Only author-run sessions are recorded ([`../examples/session-savant-2026-12-18/`](../examples/session-savant-2026-12-18/)) | Usefulness is argued, not demonstrated by a third party |
| 10 | **Prefix cache reuse** | A second request over a byte-identical 245.1k-token prefix would read most of it from cache | Both requests read **768** cached tokens. The prefix receipt proves the two prompts share 245.1k tokens byte for byte, but the provider served no measurable prefix cache | We claim prefix identity (`prefix --compare`), not cache savings. Warm-cache economics are unproven in this setup |
| 11 | **TSDB scenario near the window** ([`../bench/runs/prometheus-tsdb.whole.json`](../bench/runs/prometheus-tsdb.whole.json)) | Whole context recovers most sealed facts | **3,841,033** provider tokens (91.6% of the 4.19M window): lexical **9/10**, strict **2/10**, citations 40/40. The answer named the facts but called its line ranges "best-effort", so most verbatim quotes were not grounded near the cited range | Whole context got the facts in; the answer did not honor the quote-grounding contract. The strict number is the one charted, and this is not called a win |
| 12 | **Line-numbered pack** ([`../bench/runs/fhevm-decrypt.whole.json`](../bench/runs/fhevm-decrypt.whole.json), [`aiohttp-http.whole.json`](../bench/runs/aiohttp-http.whole.json)) | Whole-repo answers would satisfy the `path:line` evidence rules | Lexical **10/10**, strict **0/10**, **0 citations** in both. The model said the pack has no line numbers and it would not invent them. With `pack --line-numbers` the same decrypt task, key and repo scored **10/10 strict, 98/98 citations**, 1,273,933 input tokens | The plain pack is a real limitation for citation-scored tasks; `--line-numbers` is the fix, at +11% prompt tokens |
| 9 | **Scale ceiling** | One request above 4.14M provider tokens | Not attempted. The largest request is **3,841,033** provider tokens (91.6% of the 4.19M window). The provider count of a packed prompt ran 5% above the estimate on aiohttp, 27% above on prometheus and 26% above on the TSDB scenario, and the window leaves only a ~45k band between 4.14M and the ceiling | We do not claim a 4M-class request. Hitting that band reliably needs the SubQ API with a real tokenizer, not a guess |

## Corrections made after review

- The aiohttp score moved from 14/16 to **15/16** after a scorer fix (`parse_key` split on the first `|`). The key hash was committed with the run before the key was published; the score files were regenerated.
- The split cost multiple was corrected from "2.7x the 200k arm" to **5.8x** (2.7x is all three split arms combined).
- The harness limit was corrected: 10 MiB is per attachment, not per request.
- The test count is generated from the suite and checked by `make judge`; it has been wrong in the past when it was hand-typed.

## What we still believe

Whole-repo residency with a map, invariants, a checkpoint contract and verifier forks is the right shape for long-horizon work on a 4M window. The split comparison (15/16 vs 0-3/16), two independent keys agreeing, the dose curve and the near-window receipt support that. The resume contract is a design we stand behind, not a measured accuracy win.
