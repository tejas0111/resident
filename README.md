# Resident

> Retrieval doesn't fail because the ranker is bad. It fails because the budget is the binding constraint.

**Whole-repo agent workflow for long-context coding agents.** Keep the source resident, map the invariants, checkpoint a resume contract, verify against the whole.

[![Made for SubQ Savant](https://img.shields.io/badge/made%20for-SubQ%20Savant-black)](https://subq.ai)
[![Contextmaxxing Competition](https://img.shields.io/badge/Contextmaxxing-2026-blue)](https://subq.ai/contextmax)
[![License: MIT](https://img.shields.io/badge/license-MIT-green)](LICENSE)
[![Python 3.10+](https://img.shields.io/badge/python-3.10%2B-blue)](scripts/resident.py)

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
task saturates at 700k. It is n=1 per cell, the keys were written by agents, and there is
no external user; [`docs/NEGATIVE-RESULTS.md`](docs/NEGATIVE-RESULTS.md) lists all of it.

Why the long window is the point: the questions it is built for quantify over the
artifact -- "every place a token is trusted without validation", "nothing else calls
this". On a real 781k-token repo, top-k retrieval covered 1.8%, a 200k window 25.6%, and
the 4M window 100%; iterative retrieval at the same 200k budget reached 25.5%. At k=400 the
same retriever reaches 65% -- with a 507.5k payload no 200k window can hold.

The workflow: Resident is the session around the audit. It loads the working set once,
keeps it resident, maps the modules it will touch with numbered invariants, checkpoints a
resume contract when the window gets tight, forks independent verifiers from the map
instead of the diff, and lets a fresh agent resume from the contract instead of the
transcript. The only thing it summarizes is its own scratch work -- source truth stays.

**Proof strip:** **3,330,001 input tokens in one request (83% of 4M)** · 10/12 on a second sealed key · sealed-key **15/16 strict**
(split arms -- strict 0-3/16 · lexical 3-10/16) · 89/89 and 143/143 citations valid · 1.8% / 25.6% / 100% coverage on a real 781k repo · rag-iter 25.5% ·
calibration 6/6 vs 4/6 and 9/9 vs 7/9 · 72 tests · MIT

**Category:** Best Agent Workflow.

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
```

Install the skill in your harness by copying this folder into the harness's skills
directory (for OpenCode: `.opencode/skills/resident/`; for Claude Code:
`.claude/skills/resident/`; for Codex: the equivalent skills path). `SKILL.md` is the
entry point; `references/` is loaded on demand. A ready-made OpenCode install with three
slash commands is in [`integrations/opencode/`](integrations/opencode/).

## The workflow

```mermaid
flowchart LR
    A[Size<br/>manifest] --> B[Ingest<br/>dependency order]
    B --> C[Map<br/>INV-n + path:line]
    C --> D[Plan<br/>task brief]
    D --> E[Act<br/>small batches]
    E --> F[Verify<br/>whole, not diff]
    F --> G{Occupancy}
    G -->|Green / Amber| E
    G -->|Red| H[Checkpoint<br/>resume contract]
    H -->|fresh session| I[Resume<br/>no transcript]
    I --> E
    C -.-> J[[Verifier forks<br/>shared prefix]]
    J -.-> F
```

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
│   ├── resident_mcp.py       # the CLI as five MCP tools over stdio
│   ├── judge.py              # re-checks every number that must agree
│   └── test_resident.py      # stdlib unittest suite (72 cases)
├── tasks/                    # eval task files
├── keys/                     # sealed answer-key format
├── calibration/              # two planted-defect fixtures, sealed keys, blind runs
├── examples/                 # recorded runs (>1M and 781k, split arms), manifest output, walkthrough
├── demo/                     # reproducible demo renderers (workflow cut, brand film, 3D film)
├── integrations/opencode/    # OpenCode install + /resident-map, /resident-checkpoint, /resident-verify
├── docs/                     # architecture, workflow (a worked example), why long context/Savant, evaluation,
│                             # claims ledger, seam/split/resume tests
```

## For judges: the 60-second path

1. [`SKILL.md`](SKILL.md) -- the workflow in one page: contract, zones, roles.
2. [`docs/WHY-LONG-CONTEXT.md`](docs/WHY-LONG-CONTEXT.md) -- why this needs a 4M window, not retrieval: the 781k coverage table.
3. [`examples/run-T1-fhevm/`](examples/run-T1-fhevm/) -- a recorded whole-repo run: the answer, the metadata, what it proves and what it does not.
4. [`docs/CLAIMS.md`](docs/CLAIMS.md) -- every headline number, its artifact and its status. Start here if you are checking claims.
5. [`docs/EVALUATION.md`](docs/EVALUATION.md) + [`calibration/`](calibration/) -- the protocol, the sealed keys, the scores, and the paired test that is not significant.
6. [`docs/NEGATIVE-RESULTS.md`](docs/NEGATIVE-RESULTS.md) -- every result that did not go our way, in one place.
7. `make test` -- 72 tests, stdlib, no key, no network.

## The CLI

`scripts/resident.py` is stdlib-only Python 3.10+:

| Command | What it does |
| --- | --- |
| `manifest ROOT` | Inventory a repo, estimate tokens, group by directory, suggest load order, verdict against the window |
| `pack ROOT --task ...` | Emit one Markdown request: mission, repo map, every text file, task brief, output contract; `--focus PATH` adds a cross-check pass; `--cache-order` puts the stable set first and the mission last; `--receipt FILE` writes per-file hashes and a prefix hash |
| `map ROOT` | Write a `REPO_MAP.md` skeleton: modules, entry points, invariant rows, risk hotspots, load order |
| `split ROOT --parts N` | Partition a repo into token-balanced verifier slices |
| `verify ANSWER --root ROOT` | Check every `path:line` citation in an answer against the repo: file exists, line in range; `--quotes` also checks backticked quotes near their citation; `--sarif` emits SARIF 2.1.0 for CI; `--load-bearing` checks each quote is unique to the file it cites |
| `init [TARGET]` | Install the skill into a project (`--harness opencode\|claude\|codex`); OpenCode also gets the three commands |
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

Tests: `python3 scripts/test_resident.py` (or `make test`).

## Use it from an agent (MCP)

`scripts/resident_mcp.py` exposes the CLI as MCP tools (`manifest`, `pack`, `verify`,
`check`, `report`) over stdio, stdlib only:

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
| Whole-repo single request, aiohttp 1.30M | **1,371,199 input tokens** (provider usage) · **15/16** strict sealed-key recall · split arms **strict 0-3/16 · lexical 3-10/16** · 89/89 and 143/143 citations valid | `examples/run-aiohttp-1m/` |
| Context coverage, 781k-token repo | retrieval 1.8% · 200k window 25.6% · 4M window **100%** | `docs/WHY-LONG-CONTEXT.md` |
| Iterative retrieval, same 200k budget | 25.5% -- iteration does not beat the budget | `docs/EVALUATION.md` |
| Blind calibration, fixture-01 | resident **6/6** · rag-iter 4/6 | `calibration/` |
| Blind calibration, fixture-02 | resident **9/9** · rag-iter 7/9 (strict: resident 6/9, rag-iter 4/9) | `calibration/` |
| Recorded whole-repo run, 781k repo | 156/168 files read in full · **87/87** line citations valid | `examples/run-T1-fhevm/` |
| Test suite | 72 tests | `scripts/test_resident.py` |

What these do -- and do not -- show:

- **Coverage is the ceiling on correctness, not correctness.** At `k = 400` retrieval
  reaches 65%, but with a 507k-token payload that no longer fits a 200k window.
- **The calibration fixtures are small and synthetic** (9 and 14 files, n=1 per cell).
  The lexical score is an upper bound; the strict quote-grounded score is a lower bound.
  They show the pipeline can measure a gap, not that Resident is generally better.
- **The recorded run is a run, not a scored benchmark.** One repository, one task.

The full protocol -- tasks, baselines, ablations, metrics -- is in
[`docs/EVALUATION.md`](docs/EVALUATION.md), so a skeptic can rerun it.

## Built with SubQ Savant

Resident was designed, written and dogfooded with **SubQ Savant 1.4** in OpenCode.
Savant's 4M-token window is the reason the workflow exists ([the window argument, in numbers](docs/WHY-SAVANT.md)): whole-repo residency,
parallel verifier forks over a shared prefix, and checkpoint-free reasoning across an
entire artifact are only practical when the window can hold it. The skill stays useful
on smaller windows in selective mode, but its default mode is built for Savant.

## Competition

Entry for **The Contextmaxxing Competition** (Subquadratic), category **Best Agent Workflow**.
The evidence a judge needs is in [`PROOF.md`](PROOF.md); how to reproduce it is in
[`REPRO.md`](REPRO.md).

## License

MIT. See [`LICENSE`](LICENSE).
