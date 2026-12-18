# VERDICT-02 -- exhaustive

Fork brief: `fork-02-exhaustive.md`
Check: execute the discount invariant instead of trusting the test.

INV-1: PASS -- 4/4 citations resolve: billing/config.py:4, billing/pricing.py:9, billing/pricing.py:11, tests/test_pricing.py:6
INV-2: FAIL -- billing/pricing.py:9-11: apply_discount(1000, 10) returned 810, expected 900; the discount is multiplied in twice
