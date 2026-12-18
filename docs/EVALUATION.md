# Evaluation

The protocol in [`references/evals.md`](../references/evals.md) defines metrics and
baselines. This document is the project-level plan: what we run, how, and how it is
reported.

## Claim under test

> A whole-repo resident workflow finds cross-file facts that a retrieval loop misses,
> at comparable or lower cost, on the same model and repo.

If the data says otherwise, the README changes. No numbers are claimed that were not
measured.

## Setup

- **Model:** SubQ Savant (same model for every condition).
- **Repo snapshot:** a real repository pinned by commit, 1-2M tokens packed.
- **Tasks:** T1 cross-file bug, T2 multi-file refactor, T3 architecture question.
- **Answer keys:** written by hand from the repo before any run, sealed in a separate
  file.
- **Runs:** 3 per condition, median reported with range.
- **Grading:** blind -- outputs stripped of condition names before scoring.

## Conditions

| Condition | What it does |
| --- | --- |
| `rag-topk` | Retrieve top 10 chunks per turn, same model |
| `short-loop` | Force 200k window, summarize when full |
| `resident` | This workflow: whole set, map, invariants, verifier |
| `resident-nomap` | Ablation: no repo map |
| `resident-noinv` | Ablation: no invariants |
| `resident-noverify` | Ablation: no independent verifier |

## Metrics

Task success, cross-file recall, missed-dependency rate, turns to done, tokens, cost,
checkpoint-resume success, regression rate. Definitions in `references/evals.md`.

## Procedure

```bash
# 1. Size the repo and build the three prompts
python3 scripts/resident.py manifest /path/to/repo --window 4000000
python3 scripts/run_eval.py --repo /path/to/repo --task tasks/T1.md --out runs/T1

# 2. Send each condition (Savant endpoint)
python3 scripts/resident.py call --prompt runs/T1/resident/prompt.md --model <model-id>

# 3. Score blind against the sealed key
python3 scripts/score_run.py --key keys/T1.md --answer runs/T1/resident/answer.md
```

The RAG and short-loop baselines use the same task text and the same tool budget.

## Reporting template

```markdown
| Condition | Success | Cross-file recall | Missed deps | Turns | Tokens | Cost |
| --- | --- | --- | --- | --- | --- | --- |
| rag-topk |  |  |  |  |  |  |
| short-loop |  |  |  |  |  |  |
| resident |  |  |  |  |  |  |
| resident-nomap |  |  |  |  |  |  |
| resident-noinv |  |  |  |  |  |  |
| resident-noverify |  |  |  |  |  |  |
```

Fill from measured runs. An empty cell is honest; a guessed one is not.

## What counts as a win

1. Higher task success, or
2. Equal success with higher cross-file recall and fewer missed dependencies, at
   comparable cost.

Cost alone never wins. A cheap wrong answer is a loss.

## Threats to validity

- **Task selection bias.** Keys written before runs, tasks from real issues.
- **Grader bias.** Blind grading, fixed rubric.
- **Variance.** 3 runs, report range.
- **Tokenizer drift.** Report provider usage, not the `chars/4` estimate.
- **Contamination.** Do not tune tasks against the workflow.

## Calibration result

| Run | Target | Key facts | Covered | Recall |
| --- | --- | --- | --- | --- |
| `fixture-01`, blind | 9-file synthetic `taskq` service | 6 | 6 | **100%** |

The blind auditor found 10 issues (the 6 planted defects plus 4 extras) and listed 6
unverified suspicions. The key was written before the run and kept outside the repo
until scoring; the fixture, key and answer are committed under `calibration/`.

**What this proves:** the pack -> audit -> score pipeline runs end to end, and the
scorer discriminates (a null answer scores 0/6, the key itself 6/6).

**What it does not prove:** detection on real repositories. The fixture is 9 files,
~590 tokens, synthetic, and the defects were planted by the same author who wrote the
key. It is an instrument check, not a benchmark.

## Coverage comparison

How much of the target each condition can even see, same task, same budget
(`run_eval.py`, chars/4 estimate):

| Target | Budget | resident | resident-200k | rag-topk (one shot) | rag-iter |
| --- | --- | --- | --- | --- | --- |
| `fixture-01` (590 tokens) | 400 | **100%** | 66.1% | 63.9% | 63.9% |
| `fhevm-solidity` (781k) | 200k | **100%** | 25.6% | 1.8% | 25.5% |

fixture-01 numbers use `tasks/T1.md` as the task text (the original fixture task file is not
shipped): `run_eval.py --repo calibration/fixture-01 --task tasks/T1.md --budget 400`.

The iterative retriever re-ranks unseen chunks against the task plus its own previous
picks, round after round, until the budget is spent. It ends up where the plain
truncation ends up: at a fixed budget, iteration does not beat the window. The budget is
the binding constraint.

## Recall comparisons

Blind answer runs, same sealed key. `rag-iter` is capped at a token budget; `resident`
holds the whole target. **Lexical** credits a cited path plus matching claim terms.
**Strict** additionally requires a verbatim quote for that path, grounded in the file
(inline backticks, or a fenced block just below the citation).

| Fixture | Condition | Budget | Lexical | Strict |
| --- | --- | --- | --- | --- |
| `fixture-01` | `resident` | full | 6/6 (100%) | 5/6 (83.3%) |
| `fixture-01` | `rag-iter` | 400 | 4/6 (66.7%) | 4/6 (66.7%) |
| `fixture-02` | `resident` | full | 9/9 (100%) | 6/9 (66.7%) |
| `fixture-02` | `rag-iter` | 600 | 7/9 (77.8%) | 4/9 (44.4%) |

Lexical is an **upper bound**: it counts a finding even when the answer itself labels it
an inference about a file outside its prompt. Strict is a **lower bound**: it drops
correct findings that lack an inline verbatim quote. True recall sits between them.

In lexical mode the budgeted retrieval condition loses two facts per fixture. In strict
mode it loses one on fixture-01 (4/6 vs 5/6) and five on fixture-02 (4/9 vs 6/9).

n=1 per cell, two small synthetic fixtures: this shows the pipeline can measure a gap,
not that Resident is generally better.

### Paired test, fixture-02

Exact McNemar over the nine per-fact outcomes (`score_run.py --compare`):

| Mode | resident | rag-iter | Discordant (resident / rag) | Exact p |
| --- | --- | --- | --- | --- |
| Lexical | 9/9 | 7/9 | 2 / 0 | 0.5 |
| Strict | 6/9 | 4/9 | 3 / 1 | 0.625 |

Neither is significant. With nine facts, the exact test cannot reach significance unless
the discordant split is extreme -- 5-0 gives p = 0.0625. The direction favors the resident
condition; the evidence does not establish it.

### Recorded run, scored against an answer-blind key (indicative only)

`examples/run-T1-fhevm/answer.md` was scored against two keys, both kept outside this
repo:

- `key-blind.md`: 14 facts written by a fresh agent from the repository alone, never
  shown the answer. It is answer-independent, but it was written after the run, so it is
  not a sealed pre-registered key.
- `key-posthoc-lead.md`: 12 facts written by the lead after reading the answer. Biased
  toward the answer by construction; kept only as a cross-check.

| Key | Mode | Recall |
| --- | --- | --- |
| blind | Lexical | 14/14 |
| blind | Strict quote-grounded | 9/14 |
| post-hoc | Lexical | 12/12 |
| post-hoc | Strict quote-grounded | 9/12 |

The strict scores are the informative ones. The answer names every blind fact
(lexical 14/14) but grounds only 9 of 14 quotes against the cited paths; the misses are
mostly the `@fhevm/core-contracts` boundary and storage/ACL details.

### Pre-registered run (key sealed before the run)

The 14-fact blind key above was then used unchanged to score a **new** run on the same
repo and task: a fresh agent using the Resident workflow, forbidden from reading any
answer, key or evaluation directory. The key was on disk and unmodified before that run
started.

| Mode | Recall |
| --- | --- |
| Lexical | 13/14 |
| Strict quote-grounded | 13/14 |

This is a pre-registered comparison, but still n=1, one repo, one key, one scorer (the
same script). The key and the answer of this run are not shipped in the repository, so
the score cannot be re-checked here -- [`CLAIMS.md`](CLAIMS.md) marks it unsupported. It
supports "the workflow recovers most of a whole-repo fact set with grounded citations";
it does not establish a general advantage over baselines. A second scorer and repeated
runs remain open.

## The multi-scenario suite

[`bench/`](../bench/) is the runnable version of this protocol across scenarios and
budgets: a repository, a task and a key sealed by sha256 before the first run; one
OpenCode session per run; provider usage and the session id in the record; strict and
lexical recall plus a citation check on every answer. It ships the negative arms too
(truncation, retrieval, failed runs), and every chart is regenerated from the records by
`scripts/bench_charts.py`. The protocol is in [`bench/README.md`](../bench/README.md).

## Status

- [x] Harness and protocol defined
- [x] CLI support (`manifest`, `pack`, `map`, `split`, `zone`, `check`, `verify`, `call`)
- [x] Prompt builders for `resident`, `resident-200k`, `rag-topk` and coverage stats (`run_eval.py`)
- [x] One recorded whole-repo run on a real 781k-token repo (`examples/run-T1-fhevm/`)
- [x] Calibration fixture and sealed key (`calibration/`)
- [x] Blind calibration run scored: 6/6 on fixture-01 (instrument check, not a benchmark)
- [x] Multi-scenario sealed-key suite with per-run receipts (`bench/`)
- [ ] Full baseline loops and an automated grader
- [ ] Scored runs and reported numbers

Numbers land here only when the boxes are checked.
