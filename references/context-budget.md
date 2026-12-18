# Context budget

A long run fails in one of two ways: it forgets something that mattered, or it never
notices it ran out of room. The budget prevents both.

## Zones

Occupancy is `tokens in window / window size`. The policy is the same at every window
size; only the absolute numbers change.

| Zone | Occupancy | Rule |
| --- | --- | --- |
| Green | < 40% | Load freely. Explore. The window is not the constraint. |
| Amber | 40-65% | Stop exploratory reads. Batch every remaining question into one pass. |
| Red | 65-85% | Write a checkpoint **now**. Evict tool noise only. |
| Black | > 85% | No new source. Finish the current edit, checkpoint, re-hydrate deliberately. |

Same zones, three windows:

| Zone | 200k | 1M | 4M |
| --- | --- | --- | --- |
| Green | < 80k | < 400k | < 1.6M |
| Amber | 80-130k | 400-650k | 1.6-2.6M |
| Red | 130-170k | 650-850k | 2.6-3.4M |
| Black | > 170k | > 850k | > 3.4M |

Check any point: `python3 scripts/resident.py zone --tokens N --window W`.

## The ledger

Track the resident set in one table, updated after every load:

```markdown
| Item | ~Tokens | Why resident | Evictable? |
| --- | --- | --- | --- |
| repo map | 3k | index to everything | no |
| src/auth/*.py | 180k | task blast radius | no |
| full test log | 95k | one failing test matters | yes -> compress |
| package-lock.json | 210k | not needed | yes -> index |
```

The ledger is how you know *what* to evict at Red instead of panic-summarizing.

## Eviction taxonomy

| Class | Examples | Action |
| --- | --- | --- |
| **Truth** | user messages and corrections, invariants, decisions, edited source, map, checkpoint | never evict |
| **Evidence** | `path:line` pointers, failing test names, command + exit code | compress to pointers |
| **Noise** | full logs, directory listings, failed patch attempts, superseded plans, duplicate reads | evict |

Compression examples:

- 2,000-line test log -> `pytest: 3 failed (test_a, test_b, test_c); first traceback at tests/x.py:88`.
- Full `npm install` output -> `exit 0, 412 packages`.
- A directory listing you already mapped -> drop it.

## Re-hydration

Evicting noise is safe. Evicting source is not. If you must drop source:

1. Keep its entry in the map with a pointer.
2. Before acting on it, reload the whole file.
3. Never edit from the summary.

## Cost math

List price arithmetic, not a measurement -- but the shape is the point.

- Full 2M-token repo read at $0.10/M input: **$0.20**.
- 40-turn retrieval loop re-sending 100k tokens per turn: 4M tokens, **$0.40** -- and it
  still misses whatever the retriever did not rank.
- Cached input is cheaper still, so a resident prefix across many turns costs a fraction
  of re-sending the same text uncached.

Long context is not the expensive option. Repeated partial context is.

## The one rule

When in doubt: **checkpoint, then evict noise, then re-read source.** The order matters.
Checkpointing after eviction loses the thing you just dropped.
