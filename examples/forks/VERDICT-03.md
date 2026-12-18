# VERDICT-03 -- test-gap

Fork brief: `fork-03-test-gap.md`
Check: run the test that is supposed to catch a pricing violation.

INV-1: PASS -- 4/4 citations resolve: billing/config.py:4, billing/pricing.py:9, billing/pricing.py:11, tests/test_pricing.py:6
INV-2: PASS -- tests/test_pricing.py:4-6: test_discount_ten_percent passes; it asserts 810, so it witnesses the current output, not the intended 900
