# Audit report: `fixture-01` (taskq)

- **Target:** `/data/workspace/resident/calibration/fixture-01` (9 files, read only)
- **Method:** read every file, then executed the code with `python3 -B` and
  `PYTHONDONTWRITEBYTECODE=1` so nothing was written into the fixture. `pytest` is not
  installed on this machine, so the two test functions were emulated by hand.
- **Result:** 10 findings, plus 6 unverified suspicions.

---

## Findings

### 1. Inverted token-expiry check

**Path:** `taskq/auth.py:15`

```python
    return expires_at < time.time()
```

**Why it is wrong:** the docstring on line 13 says "Return True when the token is still
valid", but `<` is true only *after* expiry, so the function returns `True` for expired
tokens and `False` for fresh ones. It should be `expires_at > time.time()`. A second
problem on line 14: `token.get("expires_at", 0)` defaults to `0`, which under the
inverted comparison makes a token with *no* expiry field count as valid.

**How I would verify it:**

```python
tok = issue_token("alice")
assert check_token(tok) is True                 # currently returns False
assert check_token({"expires_at": time.time() - 1}) is False  # currently True
assert check_token({"user_id": "x"}) is False   # currently True
```

Observed: `fresh token check_token -> False`, `expired token check_token -> True`,
`missing expires_at -> True`.

---

### 2. Key mismatch: `userId` vs `user_id`

**Path:** `taskq/api.py:10`

```python
    owner = data["userId"]
```

**Why it is wrong:** `store.save_job` stores the owner under the key `"user_id"`
(`taskq/store.py:11`), and the tests read `["user_id"]` (`tests/test_smoke.py:12`).
No `"userId"` key exists, so `handle()` always raises `KeyError: 'userId'`. This also
makes the README claim that `python run.py` starts one job false: `run.py` calls
`handle()` and crashes.

**How I would verify it:**

```python
handle("job-1", issue_token("alice"), {"n": 1})   # raises KeyError: 'userId'
sorted(load_job("job-1"))                          # ['job_id', 'payload', 'retries', 'user_id']
```

Observed: `handle(job-1, fresh token) raised: KeyError 'userId'`.

---

### 3. Ignored return value of `check_token`

**Path:** `taskq/api.py:7`

```python
    auth.check_token(token)
```

**Why it is wrong:** `check_token` returns a bool, but `handle` discards it and proceeds
to `store.save_job` regardless of the result. Authorization is only consulted later inside
`worker.run_job` (line 11), so an expired/invalid token still causes a job to be written to
the store. The call should be guarded, e.g. `if not auth.check_token(token): return "denied"`
*before* line 8.

**How I would verify it:** call `handle` with a token that `check_token` judges invalid and
check the store afterwards. Observed with a fresh token (currently judged `False`):
`job saved despite check_token=False -> True`.

---

### 4. Wrong attribute name: `MAX_RETRY` does not exist

**Path:** `taskq/worker.py:12`

```python
    for attempt in range(1, config.MAX_RETRY):
```

**Why it is wrong:** the config defines `MAX_RETRIES` (`taskq/config.py:3`), not
`MAX_RETRY`. `hasattr(config, "MAX_RETRY")` is `False`, so any call that reaches the loop
raises `AttributeError: module 'taskq.config' has no attribute 'MAX_RETRY'`.

**How I would verify it:**

```python
hasattr(config, "MAX_RETRY")     # False
worker.run_job("job-1", expired)  # AttributeError
```

Observed exactly that. (For the checks below I monkeypatched `config.MAX_RETRY` in the
running interpreter only; the fixture was not modified.)

---

### 5. Off-by-one in the retry loop bound

**Path:** `taskq/worker.py:12`

```python
    for attempt in range(1, config.MAX_RETRY):
```

**Why it is wrong:** `range(1, N)` yields `N - 1` values (`1 .. N-1`), so with a retry
budget of 5 there are only 4 attempts. If attempts are 1-based the bound should be
`range(1, MAX_RETRIES + 1)`; if they are 0-based, `range(MAX_RETRIES)`.

**How I would verify it:** `len(range(1, 5)) == 4`. With `MAX_RETRY` patched to `1`,
`run_job` returns `"exhausted"` without ever entering the loop, although one retry was
configured. Observed: `run_job (MAX_RETRY=1) -> exhausted`.

---

### 6. `if attempt` is always true, so the loop never retries

**Path:** `taskq/worker.py:13-14`

```python
        if attempt:
            return f"done-after-{attempt}"
```

**Why it is wrong:** `attempt` starts at 1 and is always truthy, so the first iteration
always returns. The loop can never iterate twice, no retry logic runs, and `"exhausted"`
(line 15) is unreachable whenever `MAX_RETRY > 1`. The condition presumably intended
something like comparing the attempt against the budget or checking a failure result.

**How I would verify it:** instrument the function (or patch the missing attribute) and
observe the return value for different budgets. Observed: `"done-after-1"` for both
`MAX_RETRY=5` and `MAX_RETRY=2`, i.e. exactly one pass.

---

### 7. Off-by-one in `worker_pool`

**Path:** `taskq/worker.py:19`

```python
    return list(range(1, n))
```

**Why it is wrong:** it returns `n - 1` workers, e.g. `worker_pool(1) == []` even though one
worker was requested. If worker IDs are 1-based it should be `range(1, n + 1)`; if the
argument is a count, `range(n)`.

**How I would verify it:** observed `worker_pool(1) -> []`, `worker_pool(3) -> [1, 2]`,
`worker_pool(5) -> [1, 2, 3, 4]`.

---

### 8. README says 3 retries, config says 5

**Path:** `README.md:5` (against `taskq/config.py:3`)

```markdown
- Retries: 3 by default (see `taskq/config.py`)
```

```python
MAX_RETRIES = 5          # retry budget for failed jobs
```

**Why it is wrong:** the documentation disagrees with the code, and `store.save_job`
initializes each job's `retries` field from `MAX_RETRIES`, i.e. 5.

**How I would verify it:** `grep -rn MAX_RETRIES` shows only `config.py:3` and
`store.py:13`; the README is the only place claiming 3.

---

### 9. Smoke test asserts the inverted token behaviour

**Path:** `tests/test_smoke.py:7`

```python
    assert check_token(token) is False
```

**Why it is wrong:** `token` is freshly issued by `issue_token`, so it should be *valid*
and the assertion should be `is True`. As written the test passes only because
`check_token` is inverted (finding 1); fixing `auth.py` will make this test fail. It locks
in the bug instead of catching it. (`is False` is also an identity comparison on a bool;
`not check_token(token)` would be more robust, but the expected value is the real issue.)

**How I would verify it:** emulating the test body, `test_token_roundtrip` passes with the
current code; with correct semantics `check_token(fresh) is True`, so the same assertion
would raise `AssertionError`. `pytest` is unavailable here, so this was checked by
executing the assertions directly.

---

### 10. Optional return of `load_job` dereferenced without a check

**Path:** `taskq/api.py:9-10`

```python
    data = store.load_job(job_id)
    owner = data["userId"]
```

**Why it is wrong:** `store.load_job` is declared `dict | None` (`taskq/store.py:17`) and
returns `None` for an unknown ID, but `api.handle` subscripts it unconditionally. This
contradicts `worker.run_job`, which does check for `None` (`taskq/worker.py:10-11`).
In practice line 8 has just saved the job, so the `None` branch is only reachable if the
store write failed or the store is changed/raced; it still hides that failure behind a
`TypeError`.

**How I would verify it:** `store.load_job("missing") is None`; `None["userId"]` raises
`TypeError`. Reaching it through `handle` requires the save on line 8 not to persist.

---

## Suspected but not verified

- **Retry accounting is unused.** `job["retries"]` is written in `store.py:13` but never
  read or decremented anywhere. `run_job` ignores the loaded job apart from the `None`
  check, which suggests the retry implementation is incomplete. Intended semantics cannot
  be derived from the fixture alone.
- **Dead configuration.** `config.DEFAULT_TIMEOUT` and `config.SECRET` are never referenced.
  An unused `SECRET` is suspicious for an auth module: `check_token` accepts any dict with
  no signature/HMAC check, so tokens are trivially forgeable. Whether signing was intended
  is unverifiable from this repo.
- **`_JOBS` is not thread-safe.** The module-level dict has no locking. If `worker_pool`
  implies concurrent workers, saves/loads could race. There is no concurrent code to test.
- **README command mismatch.** `README.md:7` says `python run.py` starts one job, but it
  raises `KeyError: 'userId'` (finding 2), and this machine has no `python` executable
  (only `python3`), so the documented commands may not run verbatim here.
- **Expired-token error contract.** Because of finding 1, `worker.run_job` returns
  `"denied"` for *valid* tokens. Whether the intended API contract is a string or an
  exception is unclear.
- **Exact expiry boundary.** Whether a token expiring exactly at `time.time()` should be
  accepted (`<=`) or rejected (`<` after fixing) is a policy question I cannot verify.
