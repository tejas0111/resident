# Audit: billing service

**Direct answer:** I found 7 defects that I would call real bugs, plus 3 documentation/test inconsistencies and 1 lower-confidence design issue. The most serious are a refund authorization check that always passes (`billing/auth.py:11`), a discount that is applied twice (`billing/pricing.py:9-11`), and a payment-key mismatch that makes `run.py` crash (`billing/api.py:12` vs `billing/payments.py:10`).

All 14 files in the repository map were present in the working set; line counts match the map. I read only `prompt.md` as instructed and did not execute anything, so runtime claims below are by code inspection.

## Findings

### 1. Refund authorization always passes (security bug)
- `billing/auth.py:10-11`
- Source: `return role == "admin" or "billing"`
- Python parses this as `(role == "admin") or "billing"`. A non-empty string is truthy, so for every role other than `"admin"` the function returns `"billing"`, which is truthy. `"support"` and any unknown role can issue refunds.
- Consumer: `billing/refunds.py:7` (`if not auth.can_issue_refund(role)`).
- Fix: `return role in ("admin", "billing")`.

### 2. Discount is applied twice
- `billing/pricing.py:9-11`
- Source:
  - `fraction = percent / 100`
  - `discounted = amount_cents * (1 - fraction)`
  - `return int(discounted * (1 - fraction))`
- The `(1 - fraction)` factor is applied twice: `apply_discount(1000, 10)` returns `int(900 * 0.9) == 810`, not the intended `900`. At 10% the customer pays 81% instead of 90% of the amount.
- The test at `tests/test_pricing.py:5-6` locks this in: the comment says "not the intended 900" while asserting `== 810`.
- Fix: apply the factor once, e.g. `return round(amount_cents * (1 - fraction))`.

### 3. `read_total` reads a key that no producer sets (key mismatch)
- Reader: `billing/api.py:11-12` returns `payment["total_cents"]`.
- Producer: `billing/payments.py:10` returns a dict with keys `customer`, `amount_cents`, `status` — there is no `total_cents`.
- Caller: `run.py:6-7` prints the payment then calls `read_total(payment)`, so `python run.py` raises `KeyError: 'total_cents'` after printing the dict (by inspection; not executed).
- `README.md:8` claims `python run.py` creates one invoice; it does create one but does not complete successfully.
- Fix: read `payment["amount_cents"]` in `api.py:12`, or rename the key in `payments.py:10` and all consumers consistently.

### 4. `Invoice.total_cents` ignores discount and tax
- `billing/models.py:28-30`: `total_cents` returns `self.subtotal_cents`.
- `billing/invoices.py:13-15` computes the payable amount as discounted subtotal plus tax.
- Two different "totals" exist for the same invoice. Any consumer of `Invoice.total_cents` (the natural attribute) undercharges by the tax and overcharges by the discount. The attribute is currently unused inside the working set, which hides the bug.
- Fix: make `total_cents` the single source of truth (subtotal − discount + tax) or delete it and keep `invoices.payable_cents`.

### 5. Tax rate disagrees across four places
- `billing/config.py:4`: `TAX_RATE_PERCENT = 8.25  # percent, not a fraction`
- `billing/tax.py:6-7`: `tax_for` ignores config and hardcodes `int(subtotal_cents * 0.08)` (8%).
- `billing/tax.py:10-11`: `tax_rate_fraction()` returns `config.TAX_RATE_PERCENT / 100` (8.25%).
- `README.md:5`: says "Tax: 8%".
- Result: `tax_for(5000)` returns 400, while `tax_rate_fraction()` implies 412.5. The configured rate is silently ignored, and the two functions in the same module disagree.
- Fix: `return int(round(subtotal_cents * tax_rate_fraction()))` in `tax.py:7`, and update `README.md:5`.

### 6. `to_cents` truncates instead of rounding (off-by-one cent)
- `billing/payments.py:13-14`: `return int(amount * 100)`
- Floats: `0.29 * 100` is `28.999999999999996`, so `to_cents(0.29)` returns 28, one cent low. Any amount whose binary representation lands just below an integer is truncated.
- Used by refunds at `billing/refunds.py:9`.
- Fix: `return round(amount * 100)` (and validate the amount is non-negative).

### 7. Refunds are not checked against the captured amount
- `billing/refunds.py:6-12`
- It checks only the upper bound `cents > config.MAX_REFUND_CENTS` (`refunds.py:10-11`). It never compares against `payment["amount_cents"]`, which the payment dict carries (`billing/payments.py:10`), and there is no lower bound, so a negative amount passes and returns a negative `amount_cents` marked `"refunded"` (`refunds.py:12`).
- [Inference] The business rule is presumably `0 < cents <= min(payment["amount_cents"], MAX_REFUND_CENTS)`; the over-refund/negative-refund gap is visible in code regardless.
- Fix: validate the range against both the payment and the cap.

## Documentation / test inconsistencies

### 8. README default discount disagrees with code
- `README.md:6`: "Discounts: 10% by default."
- Actual defaults are `discount_percent=0` at `billing/api.py:6` and `billing/invoices.py:7`.
- `config.DEFAULT_DISCOUNT_PERCENT = 10` (`billing/config.py:5`) is only exposed through `pricing.default_discount()` (`billing/pricing.py:14-15`), and nothing calls it.
- Fix: either pass `pricing.default_discount()` as the default in `build_invoice`, or change the README.

### 9. Tax is computed on the undiscounted subtotal
- `billing/invoices.py:9` sets `invoice.tax_cents = tax.tax_for(invoice.subtotal_cents)` before any discount.
- `billing/invoices.py:14-15` discounts the subtotal and then adds that tax.
- [Inference] Whether tax should be on the pre- or post-discount amount is a product/jurisdiction decision, but the current code charges tax on an amount the customer never pays, and no comment documents that choice.
- Fix (if post-discount tax is intended): compute tax in `payable_cents` on the discounted amount instead.

### 10. `test_api` is weak and misses the key mismatch
- `tests/test_api.py:5-8`: asserts `payment["amount_cents"] > 5000`.
- This passes only because tax is added (5000 + 400); it would not catch a missing tax, and it never calls `read_total`, so the `total_cents` mismatch at `billing/api.py:12` is untested.
- [Inference] Add an assertion on `read_total(payment)` and on an exact expected amount.

## Checked and clean
- Roles: `README.md:7` matches `billing/config.py:7` (`admin`, `billing`, `support`).
- The role check in `billing/payments.py:7-8` is correctly oriented (`if not auth.require_role(role)`).
- There are no loops anywhere in the working set, so no off-by-one loop can exist (fact).
- `LineItem.subtotal_cents` (`billing/models.py:12-14`) is correct.

## Could not read / missing
- Nothing is missing: the entire 14-file working set is embedded in `prompt.md`, and I read only that file as instructed.
- I did not execute the code, so the `KeyError` and numeric examples are derived by inspection and arithmetic, not observed at runtime.
