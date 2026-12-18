# Checkpointing

A checkpoint is a **resume contract**, not a diary. The test: a fresh agent that reads
only the checkpoint and has the repo can continue the work without the transcript.

## When to write one

- Entering Red (> 65% occupancy) -- mandatory.
- Before a risky edit (schema change, deletion, cross-module refactor).
- After a verification (so the result is not lost).
- Before switching tasks or handing off to another role.
- Before a long tool call whose output could flood the window.

## Schema

```markdown
# Checkpoint 3

- Mission: add per-tenant rate limiting to the public API
- Occupancy: 2.7M / 4M (67.5%) - Red
- Resident set: src/api/*.py (31 files, 410k), tests/api/*.py (18 files, 180k), REPO_MAP.md (4k)
- Decisions:
  - D1: limit in middleware, not per handler (matches existing quota middleware)
  - D2: token bucket, 100 rps per tenant, burst 200
- Invariants:
  - INV-1: every 429 must include Retry-After (tests/api/test_errors.py:57)
  - INV-2: tenant id comes only from the verified claim (src/auth/claims.py:22)
- Evidence:
  - src/api/middleware.py:14 -> existing quota middleware, same registry
  - tests/api/test_quota.py:31 -> expected header format
- Open:
  - Q1: does the gateway strip Retry-After? (unverified)
  - Q2: redis or in-process bucket? blocked on D3
- Next: read src/gateway/headers.py, then implement bucket in src/api/ratelimit.py
- Evictable: full pytest log from run 4 (95k), old plan v1 (2k)
```

## Required fields

`resident.py check` enforces: `MISSION`, `OCCUPANCY`, `RESIDENT SET`, `DECISIONS`,
`INVARIANTS`, `EVIDENCE`, `OPEN`, `NEXT`.

Validate before resuming:

```bash
python3 scripts/resident.py check CHECKPOINT.md --window 4000000
```

## Quality bar

A good checkpoint:

- fits in a few hundred tokens,
- names files and line numbers, not vibes,
- records decisions with *why*, so they are not relitigated,
- keeps user corrections verbatim,
- ends with exactly one next action.

A bad checkpoint is a transcript dump, a list of "tried stuff", or a summary that drops
the one constraint the user repeated three times.

## What must survive

| Keep | Why |
| --- | --- |
| User corrections and preferences | They are not recoverable from the repo |
| Invariants with evidence | The verifier checks against them |
| Decisions and rejected alternatives | Prevents loops |
| Open questions | Prevents false completion |
| Next action | Makes resume mechanical |

## Resume procedure

1. Read the checkpoint.
2. Re-validate the map against the repo (`git status`, touched files).
3. Re-hydrate only the files named in `Next`.
4. Continue. Do not re-read the whole transcript.
