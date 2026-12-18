# Judging map

**Category: Best Agent Workflow** -- new harnesses, multi-agent systems and long-horizon
workflows. Resident is also eligible for the Grand Prize.

Why this category: Resident is not an app or a model wrapper. It is a workflow that
installs into an agent harness, defines roles and handoffs, manages long-horizon state,
and ships tooling that runs it. The OpenCode integration (`integrations/opencode/`) is the
harness surface.

## The four criteria

| Criterion | What the judges ask | Where we answer | Evidence in this repo | Open |
| --- | --- | --- | --- | --- |
| **Use of long context** | Does it depend on Savant seeing a large context in one request, in a way a short-context model with retrieval couldn't match? | [`WHY-LONG-CONTEXT.md`](WHY-LONG-CONTEXT.md), `SKILL.md` contract, `pack` | Real 781k-token repo: retrieval sees 1.8%, a 200k window 25.6%, Resident 100%; iterative retrieval at the same budget reaches 25.5% | A scored end-to-end task run on a real repo |
| **Technical execution** | Does it work, is it well built? | CLI, tests, demo renderers | 46 passing tests, deterministic output, secret-aware packing, two sealed-key calibration fixtures (resident 6/6 and 9/9 vs rag-iter 4/6 and 7/9), every command except `call` and `run` is read-only | An automated model-run eval |
| **Usefulness** | Would people actually use it? | Portable skill + OpenCode commands | Install in two commands; `/resident-map`, `/resident-checkpoint`, `/resident-verify` | No external users yet |
| **Originality** | Is it new? | Checkpoint resume-contract, zone policy, verifier forks, residency framing | [`../references/checkpointing.md`](../references/checkpointing.md), [`../references/roles.md`](../references/roles.md) | The whole-repo idea is crowded |

## Why it can win the category

1. It is a workflow artifact, not a demo: roles, handoffs, state, eviction policy.
2. It is built for the 4M window rather than adapting a 200k workflow.
3. It is installable in the harness the judges know (OpenCode + Savant).
4. It ships a tested CLI and reproducible video, so "does it work" is checkable offline.

## Where it could lose

- One scored run, not a repeated comparison: a >1M single request is shipped
  (`examples/run-aiohttp-1m/`, 15/16 strict), but it is n=1.
- No measured task-success number against a baseline on the same repository.
- The idea space is crowded: several entries also pin whole repositories.

The fixes are in [`COMPETITIVE-ANALYSIS.md`](COMPETITIVE-ANALYSIS.md): a recorded
OpenCode session on a 1M+ token repo and one scored task.
