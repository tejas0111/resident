# Audit: taskq working set

Scope: the five provided files only (`taskq/worker.py`, `taskq/auth.py`, `taskq/store.py`, `taskq/config.py`, `README.md`). Every claim cites a working-set line range. Inferences are marked as such.

## Findings (highest impact first)

### F1. Inverted token-validity check — valid tokens are rejected, expired ones accepted (critical, security)
- `taskq/auth.py:15` returns `expires_at < time.time()`, which is `True` once the expiry timestamp is in the past.
- Its own docstring (`taskq/auth.py:13`) says "Return True when the token is still valid", and `issue_token` (`taskq/auth.py:9`) sets `expires_at = time.time() + TOKEN_TTL` — a future timestamp for a fresh token.
- Cross-file effect: `taskq/worker.py:7-8` does `if not auth.check_token(token): return "denied"`, so every freshly issued token is denied and every expired token is admitted.
- Fix: `return expires_at > time.time()` (strict `>` so a token exactly at expiry is expired).

### F2. Wrong attribute name: `config.MAX_RETRY` does not exist (critical)
- `taskq/worker.py:12` reads `config.MAX_RETRY`.
- `taskq/config.py:3` defines `MAX_RETRIES` (with the S), the same name `taskq/store.py:13` uses.
- Result: `run_job` raises `AttributeError` the first time it reaches the loop; no retry path can ever run.
- Caveat: this is based on the provided `config.py` chunk; no `MAX_RETRY` definition exists in the working set (anything outside it is unreadable here).

### F3. Always-true guard: the retry loop never retries and `"exhausted"` is dead (high)
- `taskq/worker.py:12-14`: `range(1, ...)` never yields `0`, so `if attempt:` at line 13 is always true and the first iteration returns `"done-after-1"`.
- `taskq/worker.py:15` `return "exhausted"` is unreachable whenever `MAX_RETRY > 1` (inference from the code), and the job is never actually re-attempted — the loop body only formats a string.
- Effective attempts = 1 regardless of configuration.

### F4. Off-by-one in the retry range (high)
- `taskq/worker.py:12` `range(1, config.MAX_RETRY)` yields `MAX_RETRY - 1` values (1 .. MAX_RETRY-1), not `MAX_RETRY` attempts.
- If attempts are one-based: `range(1, config.MAX_RETRIES + 1)`; if zero-based: `range(config.MAX_RETRIES)`.

### F5. Off-by-one in `worker_pool` (medium)
- `taskq/worker.py:18-19` returns `list(range(1, n))`, i.e. `n - 1` workers; `worker_pool(1)` returns `[]`.
- Fix: `list(range(n))` (or `range(1, n + 1)` if worker IDs must start at 1).

### F6. README retry count disagrees with config and with behavior (medium)
- `README.md:5` says "Retries: 3 by default".
- `taskq/config.py:3` sets `MAX_RETRIES = 5`.
- Actual effective attempts: 1 (F3). Three different numbers for the same concept.

### F7. Missing expiry fails open (high, security)
- `taskq/auth.py:14` defaults a missing `expires_at` to `0`.
- With the current comparison (`taskq/auth.py:15`), `0 < now` is always true, so a token without an expiry is treated as valid forever.
- Even after fixing F1, the default silently flips meaning; make it explicit: `expires_at = token.get("expires_at")`, then `if expires_at is None: return False`.

### F8. Persisted retry state is written but never read (medium)
- `taskq/store.py:13` stores `"retries": config.MAX_RETRIES` once at save time; nothing in the working set reads or decrements it.
- `taskq/worker.py:9-11` only checks the loaded job for `None`; the job's payload and retries are ignored, so per-job retry accounting does not exist despite the field.

### F9. Job store is unbounded and has no delete path (low, inference)
- `taskq/store.py:5` `_JOBS` is a module-level dict and `taskq/store.py:8-14` only ever inserts; there is no removal API in the working set, so a long-running process grows without bound (inference: callers outside the working set could mutate `_JOBS`, but nothing here does).

### F10. Hardcoded secret in config (low, inference: deployment risk)
- `taskq/config.py:6` embeds `SECRET = "dev-only-not-a-real-secret"`. The value/comment says dev-only, so this is a smell rather than a proven leak; it is unused in the working set.

### F11. Dead config constants (info)
- `taskq/config.py:4` `DEFAULT_TIMEOUT` and `taskq/config.py:6` `SECRET` have no reader in the working set (inference: they may be used outside it).

## Checked and consistent
- The token key `expires_at` is written (`taskq/auth.py:9`) and read (`taskq/auth.py:14`) under the same name.
- `TOKEN_TTL = 3600` (`taskq/config.py:5`) matches "Tokens expire after one hour" (`README.md:6`).
- `store.load_job` returns `None` for a missing id (`taskq/store.py:17-18`) and `run_job` handles it (`taskq/worker.py:9-11`).
- All imports are used: `taskq/worker.py:3`, `taskq/auth.py:3-5`, `taskq/store.py:3`.

## Could not read / could not find
- `run.py` and the test suite referenced by `README.md:7-8` are not in the working set, so those README claims are unverified.
- Callers of `save_job` (`taskq/store.py:8`) and `worker_pool` (`taskq/worker.py:18`) are outside the working set; their impact cannot be assessed.
- No definition of `MAX_RETRY` (without the S) exists in the five provided files.
- Per instructions I read only the prepared request, not the repository on disk; the working set is ~65.8% of the repo, so anything in the remaining ~34% is unknown here.

## Minimal patch plan (before code)
1. `taskq/auth.py:15` — invert to `return expires_at > time.time()`.
2. `taskq/auth.py:14` — fail closed on a missing expiry instead of defaulting to `0`.
3. `taskq/worker.py:12` — use `config.MAX_RETRIES`; restructure so the loop performs a real attempt and only reaches `"exhausted"` after the last one (drop the always-true `if attempt:`).
4. `taskq/worker.py:19` — `list(range(n))`.
5. `taskq/store.py:13` — either drop the static `retries` field or have `run_job` consume/decrement it.
6. `README.md:5` — update the retry count to the real value (5 per `taskq/config.py:3`, once 3-5 are fixed).

Mechanical fixes only (the loop body needs the real attempt operation, which does not exist yet):

```diff
--- a/taskq/auth.py
+++ b/taskq/auth.py
@@ -11,5 +11,7 @@
 def check_token(token: dict) -> bool:
     """Return True when the token is still valid."""
-    expires_at = token.get("expires_at", 0)
-    return expires_at < time.time()
+    expires_at = token.get("expires_at")
+    if expires_at is None:
+        return False
+    return expires_at > time.time()

--- a/taskq/worker.py
+++ b/taskq/worker.py
@@ -9,10 +9,10 @@
     job = store.load_job(job_id)
     if job is None:
         return "missing"
-    for attempt in range(1, config.MAX_RETRY):
-        if attempt:
+    for attempt in range(1, config.MAX_RETRIES + 1):
+        if <attempt job>:
             return f"done-after-{attempt}"
     return "exhausted"

@@ -18,2 +18,2 @@
 def worker_pool(n: int) -> list[int]:
-    return list(range(1, n))
+    return list(range(n))
```
