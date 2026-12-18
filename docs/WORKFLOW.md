# Workflow

A worked example. The task: **add per-tenant rate limiting to a public API**, in a repo
that fits in a 4M-token window.

**Illustrative example:** the repository and the counts below are invented to show the
shape of a run; they are not measurements. The commands are real.

## 0. Size

```bash
python3 scripts/resident.py manifest ~/work/api
```

```
- Files: 1,412 text files
- Size: 22.4 MB, ~5.6M tokens
- Window: 4.00M tokens -> 140.0% (Black)
- Policy: No new source. Finish the current edit, checkpoint, then re-hydrate deliberately.
```

5.6M does not fit. Selective mode: the API surface, auth, gateway, tests and config are
the blast radius; the admin UI and generated SDK are indexed, not loaded.

Trim generated code and fixtures first:

```bash
python3 scripts/resident.py manifest ~/work/api --exclude "gen/*" --exclude "fixtures/*"
```

```
- Files: 688 text files
- Size: 9.1 MB, ~2.3M tokens
- Window: 4.00M tokens -> 57.5% (Amber)
```

Resident, with room to think. The map goes in `REPO_MAP.md`.

## 1. Ingest

Dependency order: `package.json`, `README.md`, `src/server.ts`, `src/api/*`, `src/auth/*`,
`src/gateway/*`, `tests/api/*`.

After ingestion the ledger is:

| Item | ~Tokens | Evictable? |
| --- | --- | --- |
| map | 3k | no |
| manifests + README | 8k | no |
| src/api, src/auth, src/gateway | 1.9M | no (task blast radius) |
| tests/api | 310k | no |
| full install log | 40k | yes -> compress |

## 2. Map

```markdown
## Invariants

| ID | Statement | Evidence |
| --- | --- | --- |
| INV-1 | Every 429 includes Retry-After | tests/api/test_errors.py:57 |
| INV-2 | Tenant id comes only from the verified claim | src/auth/claims.py:22 |
| INV-3 | Middleware order is auth -> quota -> handler | src/server.ts:31 |
```

The map surfaces the thing the task depends on: there is already a quota middleware with
a registry, so rate limiting belongs there, not in 40 handlers.

## 3. Plan

```markdown
# Task brief: per-tenant rate limiting
- Goal: 100 rps per tenant, burst 200, 429 + Retry-After
- In: src/api/middleware.py, src/api/ratelimit.py, tests/api/
- Out: billing, admin UI, gateway
- Proof of done: tests/api/test_ratelimit.py passes; quota tests unchanged
```

## 4. Act

First batch: the bucket + middleware wiring. Then the tests. After each batch, the map
is updated with the new module and the invariants it must preserve.

## 5. Verify

```bash
pytest tests/api -q
```

```
3 failed, 214 passed
```

Cross-check against invariants: INV-1 fails on the new 429 path. Re-read the touched file
and its caller -- the gateway strips `Retry-After` before the response leaves. That fact
was in the map's hotspot list. Fix in the gateway, not the middleware.

## 6. Checkpoint

Occupancy hit Red during the fix. The checkpoint (validated with
`resident.py check`):

```markdown
# Checkpoint 2
- Mission: add per-tenant rate limiting to the public API
- Occupancy: 2.7M / 4M (67.5%) - Red
- Resident set: src/api/*.py (31 files, 410k), tests/api/*.py (18 files, 180k), REPO_MAP.md (4k)
- Decisions:
  - D1: limit in middleware, not per handler -- matches the existing quota middleware
  - D2: token bucket, 100 rps per tenant, burst 200
- Invariants:
  - INV-1: every 429 includes Retry-After (tests/api/test_errors.py:57)
  - INV-2: tenant id comes only from the verified claim (src/auth/claims.py:22)
- Evidence:
  - src/api/middleware.py:14 -> existing quota middleware, same registry
  - tests/api/test_quota.py:31 -> expected header format
- Open:
  - Q1: does the gateway strip Retry-After? (unverified)
- Next: read src/gateway/headers.py and implement the bucket in src/api/ratelimit.py
- Evictable: full pytest log from run 4 (95k), plan v1 (2k)
```

## 7. Resume

A fresh agent reads the checkpoint, re-validates the map with `git status`, loads only
`src/gateway/headers.py` and `src/api/ratelimit.py`, and continues at `Next`. It does not
need the transcript.

## What the workflow changed

| Without Resident | With Resident |
| --- | --- |
| Retrieve chunks per question, lose the middleware-order fact | Map holds the order invariant |
| Summarize the repo, edit from the summary | Source stays resident; summaries are indexes |
| Compact at the first sign of pressure, lose corrections | Checkpoints at Red; truth is never evicted |
| Verifier reads the diff | Verifier reads the diff against invariants |
| Resume by re-reading the chat | Resume from a contract |

## The one-minute version

1. `manifest` -> resident or selective.
2. Load in dependency order; write the map with invariants.
3. Brief the task; edit in small batches.
4. Verify against the whole.
5. Checkpoint at Red; resume from the checkpoint, not the transcript.
