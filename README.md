# Resident

![Resident: the whole-repo workflow for SubQ Savant](assets/hero.svg)

**The whole-repo workflow for SubQ Savant.** Savant holds four million tokens; Resident makes that window behave like memory instead of a mailbox: keep the source resident, map the invariants, checkpoint a resume contract, verify against the whole.

[![Made for SubQ Savant](https://img.shields.io/badge/made%20for-SubQ%20Savant-black)](https://subq.ai)
[![Contextmaxxing Competition](https://img.shields.io/badge/Contextmaxxing-2026-blue)](https://subq.ai/contextmax)
[![License: MIT](https://img.shields.io/badge/license-MIT-green)](LICENSE)
[![Python 3.10+](https://img.shields.io/badge/python-3.10%2B-blue)](scripts/resident.py)
[![verify](https://github.com/tejas0111/resident/actions/workflows/verify.yml/badge.svg)](https://github.com/tejas0111/resident/actions/workflows/verify.yml)

> **Savant is the reason this works.** A 4M-token window at $0.10 per million input
> tokens, with no long-context premium, is the first context where loading an entire
> repository is cheaper than building a retrieval pipeline -- and the first where an
> agent can check a claim against every caller instead of the three chunks a ranker
> returned. Resident is the workflow built for that window, and every number below was
> measured on Savant.

**The threshold, measured (strict first).** On a 1.30M-token aiohttp repository, strict
recall against a sealed 16-fact key runs **0/16 at 100k, 3/16 at 200k, 13/16 at 400k and
15/16 from 700k up** -- the knee is between 200k and 400k, and it saturates at 700k because
every key evidence file sits before 350k. On prometheus the evidence is late (11 of 12 key
files after 1.84M tokens): the whole 3.33M request scores **10/12** strict while the 200k
and 1M arms score **0/12**.

**Three commands a judge runs:**

```bash
make test
make judge
python3 scripts/resident.py dose . --task "where does pack enforce the repo root?" --dry-run
```

**What this does not show.** That a 4M window is required for every task -- the aiohttp
task saturates at 700k, and with oracle retrieval a 138k pack beats the whole TSDB request.
It is n=1 per cell, the keys were written by agents, and there is no external user;
[`docs/NEGATIVE-RESULTS.md`](docs/NEGATIVE-RESULTS.md) lists all of it.

Why the long window is the point: the questions it is built for quantify over the
artifact -- "every place a token is trusted without validation", "nothing else calls
this". On a real 781k-token repo, top-k retrieval covered 1.8%, a 200k window 25.6%, and
the 4M window 100%; iterative retrieval at the same 200k budget reached 25.5%. At k=400 the
same retriever reaches 65% -- with a 507.5k payload no 200k window can hold.

![Cross-file coverage on a real 781k-token repository: 1.8% at top-k, 25.6% at a 200k window, 100% at the 4M window](bench/charts/bench-coverage.svg)

The workflow: Resident is the session around the audit. It loads the working set once,
keeps it resident, maps the modules it will touch with numbered invariants, checkpoints a
resume contract when the window gets tight, forks independent verifiers from the map
instead of the diff, and lets a fresh agent resume from the contract instead of the
transcript. The only thing it summarizes is its own scratch work -- source truth stays.

**Proof strip:** **3,841,033 input tokens in one request (91.6% of the 4.19M window)** · a 3,330,001-token run scored 10/12 strict · sealed-key **15/16 strict**
(split arms -- strict 0-3/16 · lexical 3-10/16) · 89/89 and 143/143 citations valid · 1.8% / 25.6% / 100% coverage on a real 781k repo · rag-iter 25.5% ·
calibration 6/6 vs 4/6 and 9/9 vs 7/9 · 88 tests · MIT

**Category:** Best Agent Workflow.

**Contents:** [The benchmark](#the-benchmark) · [The problem](#the-problem) · [The idea](#the-idea) · [Quickstart](#quickstart) · [The workflow](#the-workflow) · [What's in the box](#whats-in-the-box) · [The differentiator](#the-differentiator-measure-what-a-budget-can-see) · [The field, feature by feature](#the-field-feature-by-feature) · [For judges](#for-judges-the-60-second-path) · [The CLI](#the-cli) · [MCP](#use-it-from-an-agent-mcp) · [Measured so far](#measured-so-far) · [Documentation](#documentation) · [Built with SubQ Savant](#built-with-subq-savant) · [Competition](#competition)

---

## The benchmark

One record per run, no hand-entered numbers: [`bench/`](bench/) packs a repository, sends
it to Savant in one OpenCode session, scores the answer against a key sealed before the
run, and records the provider's own token count together with the session id. Rows
labelled `recorded` are the shipped example runs re-scored, not new sessions.

![Strict sealed-key recall by scenario and context arm](bench/charts/bench-heatmap.svg)

The shape is the argument: recall is a cliff at the budget, not a slope. The same task and
the same key score 15/16 with the whole repository resident and 0-3/16 when the budget is
200k or less. On prometheus, where the evidence is late, the 1M arm is still 0/12 while the
whole request is 10/12.

![Every recorded request: provider input tokens vs strict sealed-key recall](bench/charts/bench-scale.svg)

![Every recorded request against the 4,194,304-token window](bench/charts/bench-window.svg)

The full matrix -- every arm, including the ones that lost -- is in
[`bench/SUMMARY.md`](bench/SUMMARY.md), and the protocol is in
[`bench/README.md`](bench/README.md). A one-file dashboard is generated at
[`bench/report.html`](bench/report.html).

Three rows worth reading in full. On the TSDB scenario the 1M arm answered
*"I cannot complete this mission from the attached working set... I will not invent hops"*
-- 0/10, an honest refusal rather than a hallucination, because the head/WAL files sit past
the 1M cut. The whole 3.84M request did return them (9/10 lexical), but only 2/10 with
quotes grounded near the cited lines. Then two whole-repo answers (aiohttp-http and
fhevm-decrypt) scored **10/10 lexical but 0/10 strict with zero citations**: the model
refused to invent `path:line` because the packed files had no line numbers. We added
`pack --line-numbers`; the same decrypt task, key and repository then scored **10/10
strict with 98/98 citations** for 11% more prompt tokens. The benchmark caught a real
defect, and the fix is the next row.

Every arm also records its **ceiling**: how many of the key's files were actually in the
pack. The TSDB 1M arm has a 0/10 ceiling -- no model could have answered it. On
`fhevm-acl/200k` the ceiling is 6/10 and strict recall is 5/10: the drop from 10/10 to
5/10 is the budget, not the model. On `aiohttp-pool/200k` the ceiling is 0/10 while lexical
recall is 3/10: three plausible paths the model never saw, which strict correctly refuses
to count. That is the difference between a benchmark and a vibe.

### The receipt protocol

A benchmark row is only worth what a skeptic can re-check. Every row in `bench/runs/`
carries:

- the **packed prompt sha256** and the pack command that reproduces it;
- the **sealed key sha256** committed in `bench/SEAL.json` *before* the first run;
- the **OpenCode session id** and the provider-reported input/output/reasoning tokens;
- the **answer** and the **deterministic scorer** (lexical, strict quote-grounded, and
  every `path:line` citation checked against the pinned checkout);
- the **ceiling**: how many of the key's files were even present in that budget's pack;
- the **negative arms too**: truncation, retrieval, and every run that failed.

The **oracle arm** makes the point sharpest: pack only the files the sealed key itself
cites. That is 87k packed tokens for fhevm and 138k for TSDB (111,859 and 172,180
provider tokens), and strict recall is **10/10** and **8/10** -- better than the 200k/1M
budget arms and, on TSDB, better than the whole 3.84M request (2/10). The window is not
the only constraint; selection is. Resident maps before it truncates for exactly that
reason.

![Perfect retrieval at a fraction of the window: oracle vs whole vs best budget arm](bench/charts/bench-oracle.svg)

That is the differentiator: not a screenshot of a benchmark, but a receipt a judge can
replay.

![Anatomy of a benchmark receipt: one record fanning out to its session, usage, prompt hash, sealed key, score, citation check and answer](assets/figures/receipt.svg)

`python3 scripts/bench_charts.py` regenerates every chart from those rows.

## The web console

The Resident Console is a zero-dependency, read-only web app over this repository's
records -- the product surface, with the receipts inside it.

```bash
python3 web/server.py --port 8080   # open http://localhost:8080
python3 web/test_server.py         # API + path-guard tests
```

A judge can read the Overview, filter benchmark runs and open each receipt drawer
(session, sealed key, citations, answer), run the deterministic CLI on the bundled demo
repositories (manifest for a budget, coverage-only dose, citation and quote verification),
check `docs/CLAIMS.md` claims against their artifacts, and follow a number back to the
recorded run that produced it. The Verify tab has a planted-defect example -- two bad
citations and one ungrounded quote -- that the verifier catches in one click. Deploy steps for Railway are in [`web/README.md`](web/README.md).

---

## The problem

Retrieval-first harnesses are built for a world where context is scarce. They split the
repo, embed it, fetch the top *k* chunks, and reason over fragments. That world is over.
On SubQ Savant, a 4M-token window holds entire monorepos, years of filings, or a full
agent run in one request -- at $0.10 per million input tokens, with no long-context
premium.

When the whole artifact fits, retrieval is not a cost optimization. It is a source of
bugs: the one caller that was not retrieved, the migration that still uses the old key,
the invariant that lives in the interaction between three files.

## The idea

Treat the context window as **memory**, not as a mailbox.

1. **Residency over retrieval.** If it fits, load it. Do not retrieve what you can hold.
2. **Never edit from a summary.** Summaries are indexes into source; re-read `path:line` before changing it.
3. **Keep the map, not the transcript.** Checkpoints store decisions, invariants, evidence pointers and next actions -- never raw logs.
4. **Evict noise, never truth.** Tool spam and failed attempts can go. User corrections and invariants cannot.
5. **One pass, many questions.** Batch every open question into one read of the resident set.
6. **Verify against the whole, not the diff.** Re-read touched files and their callers.

Full workflow: [`SKILL.md`](SKILL.md). The reasoning behind it: [`docs/WHY-LONG-CONTEXT.md`](docs/WHY-LONG-CONTEXT.md).

## Quickstart

```bash
git clone https://github.com/tejas0111/resident resident && cd resident

# optional: put the `resident` command on your PATH
python3 -m pip install --user -e .

# 1. Size a repository against a 4M-token window and get a load plan
python3 scripts/resident.py manifest /path/to/repo --window 4000000

# 2. Build a single-request prompt containing the whole working set
python3 scripts/resident.py pack /path/to/repo \
  --task "Map the auth flow and list every place a token is trusted without validation." \
  --out ./auth-audit.md

# 3. Check occupancy and the required zone policy at any point
python3 scripts/resident.py zone --tokens 1800000 --window 4000000

# 4. Validate a checkpoint before resuming
python3 scripts/resident.py check examples/checkpoint-example.md --window 4000000

# 5. Watch the whole workflow run end to end on a bundled fixture (offline, seconds)
python3 scripts/tour.py
```

Install the skill in your harness by copying this folder into the harness's skills
directory (for OpenCode: `.opencode/skills/resident/`; for Claude Code:
`.claude/skills/resident/`; for Codex: the equivalent skills path). `SKILL.md` is the
entry point; `references/` is loaded on demand. A ready-made OpenCode install with three
slash commands is in [`integrations/opencode/`](integrations/opencode/).

## The workflow

![The Resident loop: manifest, ingest, map, act, verify, checkpoint, with verifier forks and the budget zones](assets/figures/loop.svg)


| Step | Artifact | Why |
| --- | --- | --- |
| Size | `manifest` output | Know whether you are resident or selective before you start |
| Ingest | resident set | Load once, in dependency order, cache-stable |
| Map | `REPO_MAP.md` | Cross-file truth, invariants, risk hotspots |
| Plan | task brief | Scope, constraints, proof of done |
| Act | diff | Small batches, map updated after each |
| Verify | re-read + tests | The diff can be right and the system wrong |
| Checkpoint | resume contract | Continue without the transcript |

## What's in the box

```
resident/
├── pyproject.toml            # `pip install -e .` exposes the `resident` command
├── PROOF.md                  # the claim ladder: what is claimed and what backs it
├── REPRO.md                  # every command a judge can run
├── SKILL.md                  # entry point (progressive disclosure)
├── references/               # residency, budget, checkpointing, roles, evals, anti-patterns
├── assets/                   # repo map, checkpoint and task brief templates
├── scripts/
│   ├── resident.py           # manifest | pack | map | split | verify | zone | check | run | call
│   ├── run_eval.py           # build eval prompts + coverage stats
│   ├── score_run.py          # recall scoring against a sealed key
│   ├── seam_test.py          # what a split cannot see, measured on an answer
│   ├── null_witness.py       # receipt for a negative claim, falsified by a plant
│   ├── split_report.py       # per-fact HTML: what each window could recover
│   ├── resident_mcp.py       # the CLI and the benchmark as ten MCP tools over stdio
│   ├── judge.py              # re-checks every number that must agree
│   ├── tour.py               # the workflow, executed end to end on a fixture
│   ├── ci_gate.py            # context-budget gate for CI
│   ├── bench.py              # scenario matrix over OpenCode sessions
│   ├── bench_charts.py       # SVG charts + SUMMARY.md + report.html from the records
│   └── test_resident.py      # stdlib unittest suite (88 cases)
├── tasks/                    # eval task files
├── keys/                     # sealed answer-key format
├── calibration/              # two planted-defect fixtures, sealed keys, blind runs
├── examples/                 # recorded runs (>1M and 781k, split arms), manifest output, walkthrough
├── bench/                    # sealed-key scenario suite, one record per run, generated charts
├── demo/                     # reproducible demo renderers (workflow cut, brand film, 3D film)
├── integrations/opencode/    # OpenCode install + four slash commands (map, checkpoint, verify, bench)
├── docs/                     # architecture, workflow (a worked example), why long context/Savant, evaluation,
│                             # claims ledger, seam/split/resume tests
```

## The differentiator: measure what a budget can see

Most harnesses measure whether an answer looked right. Resident measures what the budget
made possible, and it separates the two:

- **Coverage** -- what fraction of the files a task needs actually fit in the window
  (1.8% at top-k, 25.6% at 200k, 100% at 4M on a real 781k repo).
- **Dose** -- the same task and key at 100k, 200k, 400k, 700k and whole; the knee, not a
  single number.
- **Seam** -- which claims straddle files and can never be recovered from any slice,
  however good the ranker is. A split is not just weaker; some claims are structurally
  unavailable to it.
- **Null witness** -- a receipt for a negative claim, falsified by a planted defect, so
  "nothing else calls this" is checkable instead of rhetorical.
- **Ceiling** -- how many of the key's files were even in the pack, so a miss caused by the
  budget is not reported as a model failure.
- **Verifier forks** -- independent checks forked from the map, not the diff, sharing one
  byte-identical prefix.

That is the piece the category does not have: a workflow that treats the context budget
as the independent variable and reports where it binds. The benchmark in [`bench/`](bench/)
is the public instrument for it.

## The field, feature by feature

A checklist of what agent-harness entries in this category ship, and where Resident
stands. No competitor is named; the point is coverage, not comparison.

| Capability | Resident |
| --- | --- |
| Runnable CLI, no service required | yes -- stdlib-only `scripts/resident.py` |
| Agent skill with progressive disclosure | yes -- `SKILL.md` + `references/` |
| MCP server | yes -- `scripts/resident_mcp.py`, ten tools |
| Harness integration | yes -- OpenCode skill, four slash commands |
| CI action | yes -- `action.yml` |
| SARIF output for code scanning | yes -- `verify --sarif` |
| HTML report | yes -- `report --html`, `bench/report.html` |
| Sealed answer keys, hash before the run | yes -- `bench/SEAL.json`, `examples/run-*/key.md` |
| Same-input split ablation | yes -- four arms, one key |
| Multi-budget dose curve | yes -- 100k to whole |
| More than one repository | yes -- aiohttp, prometheus, fhevm |
| Provider usage receipts | yes -- OpenCode session exports |
| Published negative results | yes -- `docs/NEGATIVE-RESULTS.md` |
| Benchmark with generated charts | yes -- `bench/`, `scripts/bench_charts.py` |
| Session-native benchmark (OpenCode session control) | yes -- one recorded session per run |
| Recorded demo renderers | yes -- `demo/` (the final video is the submitter's) |

## For judges: the 60-second path

1. [`SKILL.md`](SKILL.md) -- the workflow in one page: contract, zones, roles.
2. [`bench/`](bench/) -- the multi-scenario benchmark: sealed keys, one receipt per run, and the charts. Start with [`bench/SUMMARY.md`](bench/SUMMARY.md).
3. [`docs/WHY-LONG-CONTEXT.md`](docs/WHY-LONG-CONTEXT.md) -- why this needs a 4M window, not retrieval: the 781k coverage table.
4. [`examples/run-T1-fhevm/`](examples/run-T1-fhevm/) -- a recorded whole-repo run: the answer, the metadata, what it proves and what it does not.
5. [`docs/CLAIMS.md`](docs/CLAIMS.md) -- every headline number, its artifact and its status. Start here if you are checking claims.
6. [`docs/EVALUATION.md`](docs/EVALUATION.md) + [`calibration/`](calibration/) -- the protocol, the sealed keys, the scores, and the paired test that is not significant.
7. [`docs/NEGATIVE-RESULTS.md`](docs/NEGATIVE-RESULTS.md) -- every result that did not go our way, in one place.
8. `make test` -- 88 tests, stdlib, no key, no network.

## The CLI

`scripts/resident.py` is stdlib-only Python 3.10+:

| Command | What it does |
| --- | --- |
| `manifest ROOT` | Inventory a repo, estimate tokens, group by directory, suggest load order, verdict against the window |
| `pack ROOT --task ...` | Emit one Markdown request: mission, repo map, every text file, task brief, output contract; `--focus PATH` adds a cross-check pass; `--cache-order` puts the stable set first and the mission last; `--receipt FILE` writes per-file hashes and a prefix hash; `--line-numbers` prefixes every source line so `path:line` citations can be exact |
| `map ROOT` | Write a `REPO_MAP.md` skeleton: modules, entry points, invariant rows, risk hotspots, load order |
| `split ROOT --parts N` | Partition a repo into token-balanced verifier slices |
| `verify ANSWER --root ROOT` | Check every `path:line` citation in an answer against the repo: file exists, line in range; `--quotes` also checks backticked quotes near their citation; `--sarif` emits SARIF 2.1.0 for CI; `--load-bearing` checks each quote is unique to the file it cites |
| `init [TARGET]` | Install the skill into a project (`--harness opencode\|claude\|codex`); OpenCode also gets the four commands |
| `prefix --receipt A --compare B` | Summarize a pack receipt, or prove two requests share a byte-identical working set |
| `fork PACK.md --roles N --out DIR` | Emit N verifier prompts sharing one byte-identical prefix, plus a `FORK.json` receipt |
| `drift --receipt R.json --root ROOT` | What changed since the request was packed: modified, removed, added files; exit 1 on drift |
| `fork-plan --checkpoint C --forks N --out DIR` | Split a checkpoint's invariants into independent verifier briefs |
| `fork-merge --dir DIR` | Merge verifier verdicts into a matrix, flagging conflicts and gaps |
| `dose ROOT --task T [--key K] [--budgets 100k,200k,whole]` | What each context budget can see; with a key, scores each arm strict and lexical and reports the knee (`--dry-run` needs no key) |
| `seam --answer A --root ROOT` | Per-claim split analysis: which claims a slice can never see (cross-file, exhaustive) |
| `report ROOT [--task T] [--answer A]` | A report card for any repository: what fits at 1M/2M/4M, what a budget can see, citation validity, and what it did not check |
| `run --cmd "..."` | Execute an explicit command and log exit code, duration and a bounded failure tail (repair ledger) |
| `zone --tokens N` | Occupancy %, zone (Green/Amber/Red/Black), policy, headroom |
| `check FILE` | Validate a checkpoint: occupancy line plus required resume fields |
| `call --prompt FILE` | POST a packed prompt to an OpenAI-compatible SubQ endpoint (`SUBQ_BASE_URL`, `SUBQ_API_KEY`); `--dry-run` prints model, size, zone and list cost with no key |

`scripts/score_run.py` scores an answer against a sealed key (`- FACT: claim | path` lines)
so every condition is graded the same way; `--strict-quotes` also requires a grounded
verbatim quote for each fact.

`scripts/bench.py` runs the sealed-key scenario matrix through OpenCode sessions, and
`scripts/bench_charts.py` regenerates the charts and the dashboard from the records. See
[`bench/README.md`](bench/README.md).

Tests: `python3 scripts/test_resident.py` (or `make test`).

## Use it from an agent (MCP)

`scripts/resident_mcp.py` exposes the CLI and the benchmark as MCP tools (`manifest`,
`pack`, `verify`, `check`, `report`, `bench_list`, `bench_receipt`, `dose`, `seam`,
`key_verify`) over stdio, stdlib only:

```json
{"mcpServers": {"resident": {"command": "python3", "args": ["/path/to/resident/scripts/resident_mcp.py"]}}}
```

Any MCP-capable agent (OpenCode, Claude Code, Cursor) can then call Resident directly.

## Measured so far

Every number below is traceable to an artifact or a command in this repo;
[`docs/CLAIMS.md`](docs/CLAIMS.md) marks the ones that are not.

| What | Result | Where |
| --- | --- | --- |
| Fix localization, real maintainer commit | **4/4** sealed constructs · 13/13 citations · 1,318,035 input tokens | `examples/fixbench/` |
| Near-window single request, prometheus 2.61M packed | **3,330,001 input tokens** (provider usage, 83.3% of 4M) · **10/12** strict sealed-key recall · 143/143 citations valid | `examples/run-prometheus-3m/` |
| Largest recorded request, TSDB 3.04M packed | **3,841,033 input tokens** (provider usage, 91.6% of the 4.19M window) · 9/10 lexical · 2/10 strict · 40/40 citations valid | `bench/runs/prometheus-tsdb.whole.json` |
| Oracle-retrieval arm, key files only | fhevm **10/10** strict at 111,859 provider tokens · TSDB **8/10** strict at 172,180 (whole 3.84M: 2/10, 1M: 0/10) | `bench/` |
| Whole-repo single request, aiohttp 1.30M | **1,371,199 input tokens** (provider usage) · **15/16** strict sealed-key recall · split arms **strict 0-3/16 · lexical 3-10/16** · 89/89 citations valid | `examples/run-aiohttp-1m/` |
| Context coverage, 781k-token repo | retrieval 1.8% · 200k window 25.6% · 4M window **100%** | `docs/WHY-LONG-CONTEXT.md` |
| Iterative retrieval, same 200k budget | 25.5% -- iteration does not beat the budget | `docs/EVALUATION.md` |
| Blind calibration, fixture-01 | resident **6/6** · rag-iter 4/6 | `calibration/` |
| Blind calibration, fixture-02 | resident **9/9** · rag-iter 7/9 (strict: resident 6/9, rag-iter 4/9) | `calibration/` |
| Recorded whole-repo run, 781k repo | 156/168 files read in full · **87/87** line citations valid | `examples/run-T1-fhevm/` |
| Multi-scenario benchmark, sealed keys | one receipt per run: scenario, arm, provider tokens, session id, strict/lexical recall, citation check | `bench/` |
| Test suite | 88 tests | `scripts/test_resident.py` |

What these do -- and do not -- show:

- **Coverage is the ceiling on correctness, not correctness.** At `k = 400` retrieval
  reaches 65%, but with a 507k-token payload that no longer fits a 200k window.
- **The calibration fixtures are small and synthetic** (9 and 14 files, n=1 per cell).
  The lexical score is an upper bound; the strict quote-grounded score is a lower bound.
  They show the pipeline can measure a gap, not that Resident is generally better.
- **The recorded run is a run, not a scored benchmark.** One repository, one task.
- **The oracle arm is a diagnostic, not a policy.** Packing exactly the key's files is
  cheating by construction: it measures whether the model can use the evidence when it is
  present, not what a real selector can find. It says a budget miss is not always a
  window miss.

The full protocol -- tasks, baselines, ablations, metrics -- is in
[`docs/EVALUATION.md`](docs/EVALUATION.md), so a skeptic can rerun it.

## Documentation

| Document | What it covers |
| --- | --- |
| [`SKILL.md`](SKILL.md) | the workflow in one page: contract, zones, roles |
| [`PROOF.md`](PROOF.md) | the claim ladder: every claim, its artifact and its status |
| [`REPRO.md`](REPRO.md) | every command a judge can run, in order |
| [`docs/ARCHITECTURE.md`](docs/ARCHITECTURE.md) | how the CLI and its scripts fit together |
| [`docs/WORKFLOW.md`](docs/WORKFLOW.md) | a worked example of a Resident session |
| [`docs/TOUR.md`](docs/TOUR.md) | the 13-stage executable tour and what each stage proves |
| [`docs/KEY-PROTOCOL.md`](docs/KEY-PROTOCOL.md) | commit-reveal answer keys: seal before the run, verify after |
| [`docs/FORK-EXAMPLE.md`](docs/FORK-EXAMPLE.md) | a verifier-fork run with a confirmed row, a conflict and a gap |
| [`docs/CI-GATE.md`](docs/CI-GATE.md) | gating a repository on the context budget in CI |
| [`docs/SEAM-REPORT.md`](docs/SEAM-REPORT.md) | the per-claim seam analysis as an HTML page |
| [`docs/WHY-LONG-CONTEXT.md`](docs/WHY-LONG-CONTEXT.md) | the coverage argument, with the retrieval numbers |
| [`docs/WHY-SAVANT.md`](docs/WHY-SAVANT.md) | the window and cost argument for SubQ Savant |
| [`docs/EVALUATION.md`](docs/EVALUATION.md) | tasks, baselines, ablations and metrics |
| [`docs/SPLIT-TEST.md`](docs/SPLIT-TEST.md) | the four-arm split comparison and the dose curve |
| [`docs/SEAM-TEST.md`](docs/SEAM-TEST.md) | what a split can never see, measured on an answer |
| [`docs/RESUME-TEST.md`](docs/RESUME-TEST.md) | the checkpoint contract, including the flat result |
| [`docs/CLAIMS.md`](docs/CLAIMS.md) | every headline number with its artifact and status |
| [`docs/NEGATIVE-RESULTS.md`](docs/NEGATIVE-RESULTS.md) | every null, retraction and limit, in one place |
| [`bench/README.md`](bench/README.md) | the sealed-key benchmark protocol |

## Built with SubQ Savant

Resident was designed, written and dogfooded with **SubQ Savant 1.4** in OpenCode.
Savant's 4M-token window is the reason the workflow exists ([the window argument, in numbers](docs/WHY-SAVANT.md)): whole-repo residency,
parallel verifier forks over a shared prefix, and checkpoint-free reasoning across an
entire artifact are only practical when the window can hold it. The skill stays useful
on smaller windows in selective mode, but its default mode is built for Savant.

The benchmark runs through OpenCode session control: each scenario is one archived session
(`opencode run --session`), exported for its provider usage, so a row can be traced back to
the session that produced it.

## Competition

Entry for **The Contextmaxxing Competition** (Subquadratic), category **Best Agent Workflow**.
The evidence a judge needs is in [`PROOF.md`](PROOF.md); how to reproduce it is in
[`REPRO.md`](REPRO.md).

**The one-line case:** the category builds harnesses for a scarce context; Resident is the
harness for the window Savant actually provides -- and it ships the instrument that shows
where the budget binds, with every number traceable to a session.

**What no other entry we reviewed ships:** a budget treated as the independent variable
(ceiling, dose, seam, oracle retrieval), a receipt for every number (OpenCode session id,
provider usage, prompt hash, key hash sealed before the run, a hash-chained ledger), and
its own negative results. The workflow is the product; the instrument is why you can
believe it.

## License

MIT. See [`LICENSE`](LICENSE).
