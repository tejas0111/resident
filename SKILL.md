---
name: resident
description: Whole-repo workflow for long-context agents. Use when the repository or corpus fits in the context window and the task needs cross-file reasoning - architecture audits, multi-file refactors, migrations, onboarding, incident forensics, security review. Keeps source truth resident instead of retrieving chunks.
---

# Resident

Most agent workflows treat context as scarce: chunk the repo, summarize the chunks,
reason over the summaries. On a million-token model that is self-defeating. Resident
spends the window instead of rationing it: load the working set once, keep it, and
reason across all of it.

The only thing Resident summarizes is its own scratch work. Source truth stays.

**Paths:** everything below (`references/...`, `assets/...`, `scripts/...`) is relative to
the directory containing this file. When running shell commands from another directory,
prefix them with the skill directory -- for an OpenCode install that is
`.opencode/skills/resident/`.

## When to use Resident

- The task needs three or more files in one thought: cross-module refactors, API
  migrations, auth-flow audits, "why does this break only in prod" forensics.
- The repository (or the coherent slice you need) fits in the window with room to think.
- You will touch the same working set repeatedly: onboarding, review, long-horizon
  feature work.

Skip it for one-file edits, throwaway questions, or when the working set is far larger
than the window. Resident still applies there, but in **selective mode**: load the
largest coherent slice, keep an index to the rest, and re-hydrate on demand.

## The contract

1. **Residency over retrieval.** If it fits, load it. Do not retrieve what you can hold.
2. **Never edit from a summary.** Summaries are indexes into source. Re-read `path:line`
   before changing it.
3. **Keep the map, not the transcript.** Checkpoints store decisions, invariants,
   evidence pointers and next actions -- never raw logs.
4. **Evict noise, never truth.** Tool spam and failed attempts can go. User corrections
   and invariants cannot.
5. **One pass, many questions.** Batch every open question into a single read of the
   resident set instead of N round trips.
6. **Verify against the whole, not the diff.** After edits, re-read the touched files and
   their callers.

## The loop

0. **Size.** Run `python3 <skill-dir>/scripts/resident.py manifest ROOT`. If the repo fits,
   go resident. If not, choose the largest coherent slice and index the rest.
1. **Ingest.** Load files in dependency order: manifests and READMEs first, then entry
   points, then the modules named by the task. Keep the file list in the map.
2. **Map.** Write `REPO_MAP.md`: modules, entry points, data flow, invariants
   (`INV-1`, `INV-2`, ...), risk hotspots. This is your index for the rest of the run.
3. **Plan.** Convert the request into a task brief: goal, constraints, touched areas,
   proof of done.
4. **Act.** Edit in small coherent batches. After each batch, update the map and the
   checkpoint.
5. **Verify.** Re-read touched files plus callers. Run the narrowest test that can fail.
   Compare the diff against the invariants.
6. **Checkpoint.** At every zone boundary, write a resume contract: mission, occupancy,
   resident set, decisions, invariants, evidence, open threads, next action.

Read `references/context-budget.md` before your first long run. Read
`references/checkpointing.md` before your first checkpoint.

## Zones

Track occupancy as a fraction of the window. Full policy: `references/context-budget.md`.

| Zone | Occupancy | Rule |
| --- | --- | --- |
| Green | < 40% | Load freely. Explore. |
| Amber | 40-65% | Stop exploratory reads. Batch remaining questions. |
| Red | 65-85% | Write a checkpoint now. Evict tool noise only. |
| Black | > 85% | No new source. Finish the current edit, checkpoint, then re-hydrate deliberately. |

On a 4M-token window, 40% is still 1.6M tokens: most repositories never leave Green.
That is the point.

## Roles

Single agent by default: you are cartographer, planner, surgeon and verifier in
sequence.

For large jobs, split: a **cartographer** ingests and maps; a **planner** briefs; one or
more **surgeons** edit disjoint areas; **verifier** forks re-read the result against the
invariants. All roles share the same resident prefix so the prompt cache stays warm. See
`references/roles.md`.

## Do not

- Do not RAG a repo that fits.
- Do not replace source files with summaries and then edit from memory.
- Do not compact away user corrections, invariants, or evidence pointers.
- Do not start a second task before checkpointing the first.
- Do not trust a map you have not re-validated after edits.

## Reference map

| File | Read it when |
| --- | --- |
| `references/residency.md` | Deciding what stays resident and what gets indexed |
| `references/context-budget.md` | Long runs, zones, eviction, cost math |
| `references/checkpointing.md` | Before writing a checkpoint or resuming |
| `references/roles.md` | Multi-agent topologies and handoffs |
| `references/evals.md` | Measuring whether the workflow actually helps |
| `references/anti-patterns.md` | The workflow feels clever but the output got worse |

## Tooling

`scripts/resident.py` ships with the skill:

- `manifest ROOT` -- size a repo, plan a load order, check it against the window.
- `pack ROOT --task "..."` -- build a single-request prompt containing the whole working set
  (`--focus PATH` appends a cross-check pass against all of it).
- `map ROOT` -- write a `REPO_MAP.md` skeleton (modules, entries, invariants, hotspots).
- `split ROOT --parts N` -- partition a repo into token-balanced verifier slices.
- `verify ANSWER.md --root ROOT` -- check every `path:line` citation: file exists,
  line in range. Exit 1 on any bad citation. `--quotes` also checks backticked quotes
  against a window around the cited line (heuristic; `--strict-quotes` makes it fail).
- `run --cmd "..." --out DIR` -- run an explicit check and keep only the failure tail,
  exit code and duration, so the repair loop gets evidence instead of a flooded window.
- `zone --tokens N` -- occupancy, zone, policy, headroom.
- `check CHECKPOINT.md` -- validate a checkpoint's occupancy and required fields.
- `call --prompt FILE` -- send a packed prompt to an OpenAI-compatible SubQ endpoint
  (`--dry-run` sizes it first).
- `init [TARGET] [--harness opencode|claude|codex]` -- install the skill into a project;
  OpenCode also gets the three commands.
- `prefix --receipt A --compare B` -- prove two packed requests share the same prefix.
- `seam`, `report`, `init` -- split analysis, a report card, and one-command install.
- `scripts/resident_mcp.py` -- the same tools over MCP stdio for any MCP-capable agent.
  (needs `SUBQ_BASE_URL` and `SUBQ_API_KEY`).
