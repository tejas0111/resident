# Planned invariants -- calibration/fixture-02

The three verifier forks are briefed against this list. `fork-merge` only sees
verdicts, so an invariant that no verifier answers is recorded by
`merge_matrix.py` in the Gap section of `matrix.md`.

- INV-1: Every `path:line` citation used as evidence in a verdict resolves in `calibration/fixture-02`.
- INV-2: `pricing.apply_discount(1000, 10)` returns 900 -- a 10% discount applied once.
- INV-3: Only the `admin` role can issue a refund (`auth.can_issue_refund`).
