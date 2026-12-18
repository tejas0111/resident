# Roles and handoffs

One agent is the default. Split only when the job is big enough that parallelism or
independent verification pays for the coordination.

## The roles

| Role | Reads | Produces | Never produces |
| --- | --- | --- | --- |
| **Cartographer** | The whole working set | `REPO_MAP.md` (modules, entry points, data flow, invariants, hotspots) | A task plan |
| **Planner** | Map + task | `TASK_BRIEF.md` (goal, constraints, scope, proof of done) | Code |
| **Surgeon** | Map + brief + relevant source | A diff, touched-file list, updated map entries | A verdict on its own work |
| **Verifier** | Map + invariants + source + diff | Verdict with evidence (`path:line`) | Fixes |
| **Archivist** | Checkpoint + map | Updated checkpoint, eviction list | New decisions |

## Handoff contracts

Hand off artifacts, not chat.

- Cartographer -> Planner: the map, with invariants numbered `INV-n` and each backed by
  `path:line`.
- Planner -> Surgeon: the brief, with in-scope and out-of-scope explicit.
- Surgeon -> Verifier: the diff, the touched files, and the invariants it believes it
  preserved. Not its reasoning about why the diff is correct.
- Verifier -> Planner: pass/fail per invariant, with evidence. A fail reopens the brief.

A handoff that says "here is what I did" without the artifact is a handoff that loses
information.

## Topologies

**Solo** -- one agent plays every role in sequence. Best for repos that fit comfortably
and tasks under a day.

**Pipeline** -- cartographer -> planner -> surgeon -> verifier. Best for one large,
well-scoped change.

**Fan-out verifiers** -- after the surgeon's diff, N verifiers fork from the same
resident prefix, each checking a different invariant or test area. Best when a wrong
answer is expensive.

**Disjoint surgeons** -- parallel writers on non-overlapping areas, each with its own
checkpoint. Best for migrations. Never let two surgeons write the same file.

## Shared prefix, warm cache

Every role should see the same stable prefix in the same order: map, then source, then
its specific brief. Forks append their brief at the end. This keeps the provider's
prefix cache warm and keeps every agent reasoning about the same version of the repo.

## Failure modes

| Failure | Symptom | Fix |
| --- | --- | --- |
| Drift | Agents disagree about the same file | One map, one repo snapshot, handoff by artifact |
| Duplicate reads | Everyone re-ingests the repo | Cartographer ingests once; others read the map |
| Verifier capture | Verifier trusts the surgeon's summary | Verifier forks from the map, reads source and diff itself |
| Write collision | Two surgeons touch one file | Partition by path before dispatch |
| Transcript handoff | Long chat summary replaces the artifact | Handoff files only: map, brief, checkpoint |
| Premature split | Coordination cost > task | Stay solo until the map is stable |

## Rule of thumb

Split when a verifier can be **independent**, or when writers can be **disjoint**.
Otherwise one agent with the whole context beats three agents with fragments.
