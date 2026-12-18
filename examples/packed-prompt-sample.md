# Resident request

You are working on a whole artifact, not fragments of it. Everything below is the working set.

## Mission

Which checkpoint fields are required by resident check, and what is the quality bar for each?

## Operating rules

- The working set is already here. Do not ask for files that are present.
- Cite claims as `path:line` or `path:start-end`.
- Never edit from memory: quote the source you are changing.
- Separate facts from inferences and mark inferences.
- If something is missing, say what and why it matters.

## Working set

- 3 files, ~786 tokens (0.0% of a 4.00M window, Green)

## Repository map

| File | Lines | ~Tokens |
| --- | --- | --- |
| `checkpoint-template.md` | 39 | 305 |
| `repo-map-template.md` | 58 | 289 |
| `task-brief-template.md` | 48 | 192 |

## Files

### `checkpoint-template.md`

````markdown
# Checkpoint template

Copy, fill, and validate with `python3 scripts/resident.py check CHECKPOINT.md`.
Every field is required. Keep it under a few hundred tokens.

```markdown
# Checkpoint <N>

- Mission: <one sentence, the actual goal>
- Occupancy: <used> / <window> (<pct>%) - <zone>
- Resident set: <paths (files, tokens)>, <map>, <checkpoint>
- Decisions:
  - D1: <decision> -- <why>
  - D2: <decision> -- <why>
- Invariants:
  - INV-1: <statement> (<path:line>)
  - INV-2: <statement> (<path:line>)
- Evidence:
  - <path:line> -> <what it proves>
  - <command> -> <exit code / result>
- Open:
  - Q1: <question, blocked on what>
- Next: <exactly one action, with file and command>
- Evictable: <what can go, and why it is safe>
```

## Field notes

| Field | Bar |
| --- | --- |
| Mission | The goal, not the task list |
| Occupancy | Measured or estimated, with zone |
| Resident set | Paths and token counts, not "the repo" |
| Decisions | Each with a reason, so it is not relitigated |
| Invariants | Numbered, each backed by evidence |
| Evidence | Pointers, not pasted logs |
| Open | Real unknowns, not a to-do list |
| Next | One action; a fresh agent can execute it |
| Evictable | Noise only; never truth |
````

### `repo-map-template.md`

````markdown
# Repo map template

The map is the index every later decision points at. Keep it short, current and
evidence-backed.

```markdown
# Repo map: <name>

- Snapshot: <commit>
- Mode: resident | selective
- Resident set: <N files, ~T tokens (P% of window)>
- Map updated: <when>

## Modules

| Module | Path | Responsibility | Entry points |
| --- | --- | --- | --- |
|  |  |  |  |

## Entry points

| Entry | Path | What it starts |
| --- | --- | --- |
|  |  |  |

## Data flow

<one paragraph or a mermaid diagram; request -> ... -> storage>

## Invariants

| ID | Statement | Evidence | Checked by |
| --- | --- | --- | --- |
| INV-1 |  | `path:line` | test / command |

## Risk hotspots

| Path | Why risky | Load before touching |
| --- | --- | --- |
|  |  |  |

## Archive index (selective mode)

| Path | One line | Load when |
| --- | --- | --- |
|  |  |  |

## Open questions

- Q1:
```

## Rules

- Every invariant has `path:line` evidence. No evidence, no invariant.
- Every module has a responsibility in one line.
- Hotspots are where a small diff can break something far away.
- Update after every batch of edits. A stale map is worse than no map.
````

### `task-brief-template.md`

````markdown
# Task brief template

The brief is the contract between planning and editing. One page maximum.

```markdown
# Task brief: <name>

- Goal: <one sentence>
- Why now: <the user-visible reason>

## Constraints

- <must>
- <must not>

## Scope

- In: <paths / modules>
- Out: <paths / modules, explicitly>

## Touch map

| Area | Path | Expected change |
| --- | --- | --- |
|  |  |  |

## Proof of done

- [ ] <test / command that must pass>
- [ ] <behavior that must hold>
- [ ] <invariant that must still hold>

## Risks

| Risk | Mitigation |
| --- | --- |
|  |  |

## Open questions

- Q1:
```

## Rules

- "Out" is as important as "In". Write it.
- Proof of done is executable, not a feeling.
- If the brief needs more than one page, the task is too big: split it.
````

## Output contract

1. Answer the mission directly first.
2. Cite every claim with a file and line range.
3. List anything you could not read or could not find.
4. Mark inferences as inferences.
5. If the mission needs a change, give a minimal patch plan before code.
