# Calibration

A tiny planted-defect fixture for exercising the workflow and the scorer. It is **not** a
benchmark: nine files, ~590 tokens, six planted defects. A high score here means the
pipeline works, not that the workflow finds real bugs in real repositories.

## Layout

```
calibration/
├── fixture-01/          # the target (a small taskq service)
├── fixture-02/          # the target (a 14-file billing service)
├── keys/                # sealed keys, committed AFTER the run
└── runs/                # the blind runs' answers
```

## Protocol

1. Write the key first, from the fixture, by hand. Keep it outside the repository while
   the run is blind (`/data/tmp/fixture-01.key.md`).
2. Give the auditor only the fixture directory. No key, no hints, no other context.
3. Score: `python3 scripts/score_run.py --key <key> --answer <answer>`.
4. Commit the answer and the key together, after scoring.
5. Read the misses by hand: the scorer is lexical, not a judge.

## Fixture-01

A tiny job service with six planted defects:

- an inverted token-expiry check,
- a config attribute typo (`MAX_RETRY` vs `MAX_RETRIES`),
- a store/API key mismatch (`user_id` vs `userId`),
- an ignored auth return value,
- an off-by-one worker pool,
- README/code drift on the retry count.

Runtime symptoms: `python3 run.py` raises `KeyError: 'userId'`; a freshly issued token is
rejected by `check_token`; `config.MAX_RETRY` does not exist.

## Fixture-02

A 14-file billing service with nine planted defects spread across eight files: a discount
applied twice, a hardcoded tax rate that ignores config, tax computed on the pre-discount
subtotal, an always-true role check, an `Invoice.total_cents` that ignores tax, an API key
mismatch, a refund that never checks payment status, README/config drift, and a test that
asserts the buggy output.

Runtime symptoms: `python3 run.py` raises `KeyError: 'total_cents'`; a 10% discount on
1000 returns 810 instead of 900; the support role can issue refunds.

Both fixtures are scored in `docs/EVALUATION.md` under "Recall comparisons".

## Known limits

- Synthetic and tiny; defects were planted by the same person who wrote the key.
- The lexical scorer can mark a correct finding WEAK if the wording differs from the key.
- One run is an anecdote. Compare conditions before drawing conclusions.
