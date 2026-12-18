# Review: taskq (calibration/fixture-01)

The service is small, but the defects reinforce each other: the auth check is inverted, the worker reads a config name that does not exist, and the store and the API disagree about the owner field. Together they explain the runtime symptoms in the fixture README.

## Findings

1. **Token expiry is inverted.** `taskq/auth.py:15` returns `expires_at < time.time()` for a fresh token, and the guard looks like it was written as `return expires_at <= time.time()`.

2. **The worker retry loop cannot run.** `taskq/worker.py:12` reads `config.MAX_RETRY`, so the first job raises AttributeError; even with the name fixed, worker_pool drops the last worker.

3. **The store and the API use different owner keys.** `taskq/store.py:11` writes `"user_id": owner`, while `taskq/api.py:10` reads `data["userId"]`, so every handled job raises `KeyError: 'userId'`.

4. **The queue appears to share a token across jobs.** `taskq/queue.py:8` looks like it reuses the first job's token for the rest of the batch.

5. **The retry budget is misdocumented.** The README promises 3 retries, but `taskq/config.py:9` is where the timeout and retry settings live and the values have drifted from the prose.

## Tests

`tests/test_smoke.py` encodes the broken behaviour instead of catching it: `test_token_roundtrip` asserts that a freshly issued token is invalid, so the inverted comparison passes CI. `test_store_roundtrip` only reads the store's own key, so it never notices that the API expects a different one.
