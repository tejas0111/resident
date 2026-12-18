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
