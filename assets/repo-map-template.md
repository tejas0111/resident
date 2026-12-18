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
