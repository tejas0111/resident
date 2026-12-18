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
