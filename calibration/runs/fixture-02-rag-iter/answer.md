# Audit: billing working set

## Findings (ranked)

### 1. Critical: refund authorization always passes (truthiness bug)
`billing/auth.py:10-11`:
```python
def can_issue_refund(role: str) -> bool:
    return role == "admin" or "billing"
```
Python parses this as `(role == "admin") or "billing"`. Since the non-empty string `"billing"` is always truthy, the function returns `True` for **every** role, including `"support"`. The check at `billing/refunds.py:7-8` (`if not auth.can_issue_refund(role): raise PermissionError`) is therefore dead, and the default role `"support"` at `billing/api.py:15-16` can issue refunds. This is a wrong/inverted check and an authorization bypass.
Fix: `return role in ("admin", "billing")` (or `role == "admin" or role == "billing"`).

### 2. `Invoice.total_cents` disagrees with the invoice payable calculation
- `billing/models.py:21-22` declare `discount_percent` and `tax_cents` on `Invoice`.
- `billing/models.py:28-30` compute `total_cents` as just `self.subtotal_cents` — it ignores both `discount_percent` and `tax_cents`.
- `billing/invoices.py:13-15` compute `payable_cents` as the discounted subtotal plus tax, and `billing/invoices.py:9` populates `tax_cents`.

So the same invoice has two different "totals" (`models.py:28-30` vs `invoices.py:13-15`). Any consumer that uses `Invoice.total_cents` (e.g. payment capture or `read_total`) undercharges tax and overcharges the discount. Inference: which one is authoritative cannot be confirmed without the consumers in `payments.py`, but the two definitions are inconsistent as written.

### 3. Tax is computed on the pre-discount subtotal
`billing/invoices.py:9` computes tax from `invoice.subtotal_cents` (before discount), while `billing/invoices.py:14-15` applies the discount to the subtotal and then adds that tax. If tax should apply to the discounted amount, tax is overstated whenever `discount_percent > 0`. Inference: the correct tax base depends on `tax.py`, which is not in the working set.

### 4. Payment-dict key usage is inconsistent across callers
- `billing/api.py:12` reads `payment["total_cents"]`.
- `billing/refunds.py:12` reads `payment["customer"]` and returns keys `{"customer", "amount_cents", "status"}`.
- `billing/models.py:19` names the field `customer_id`, not `customer`.

Concrete cross-call hazard: `api.refund_payment` returns the dict from `refunds.refund` (`billing/api.py:16`), and if that dict is passed to `api.read_total`, it raises `KeyError: "total_cents"` because the refund only provides `amount_cents` (`billing/refunds.py:12`). Inference: the actual schema of `payments.capture` is unknown, so I cannot say which key is the "wrong" one, only that these consumers disagree.

### 5. Refund amount validation is one-sided
`billing/refunds.py:9-11` only rejects `cents > config.MAX_REFUND_CENTS`. A negative (or zero) amount passes and produces a negative refund entry at `billing/refunds.py:12`. It also never checks the amount against the original payment or its status. Inference: business rules are not visible, but a lower-bound check (`cents <= 0`) is clearly missing. Float-to-cents rounding is delegated to `payments.to_cents` (`billing/refunds.py:9`), which I could not inspect.

### 6. Two sources of truth for role permissions
`billing/auth.py:6-7` (`require_role`) uses `config.SUPPORTED_ROLES`, but `billing/auth.py:10-11` (`can_issue_refund`) hardcodes `"admin"`/`"billing"` instead. Even after fixing finding 1, the two role checks will drift whenever `SUPPORTED_ROLES` changes.

### 7. Config snapshot bound at import time (minor)
`billing/auth.py:6` uses `config.SUPPORTED_ROLES` as a default argument, which is evaluated once at import. Runtime changes to the config will not affect `require_role`. Inference: minor unless config is mutated at runtime.

## Checked for and not found
- **Off-by-one loops:** no index-based loops exist in the five files; only the `sum(...)` comprehension at `billing/models.py:26`. Nothing to report.
- **Wrong attribute names on the models:** every attribute used on `Invoice`/`LineItem` (`billing/invoices.py:9,14-15`; `billing/models.py:26,30`) resolves to a declared field or property (`billing/models.py:19-30`, `billing/models.py:12-14`).
- **Ignored return values:** none of the shown calls discard a return value; the closest issue is `total_cents` ignoring fields, covered in finding 2.
- **Inverted bounds checks:** the only bound check, `billing/refunds.py:10`, is directionally correct; it is just incomplete (finding 5).

## Could not read / could not find
- `billing/payments.py` (`capture`, `to_cents`), `billing/pricing.py` (`apply_discount`), `billing/tax.py` (`tax_for`), and `billing/config.py` (`SUPPORTED_ROLES`, `MAX_REFUND_CENTS`) are not in the working set, so findings 2–6 about their behavior are inferences.
- No prose documentation was in the working set; only module docstrings, which are too terse to contradict the code.

## Minimal patch plan
1. `billing/auth.py:11` — fix the precedence bug: `return role in ("admin", "billing")`; ideally derive the set from `config.SUPPORTED_ROLES` to remove finding 6.
2. `billing/models.py:28-30` — make `total_cents` apply the discount and add tax, matching `billing/invoices.py:13-15` (use a shared helper to avoid a circular import).
3. `billing/invoices.py:9` — if tax is meant to be post-discount, compute it on `pricing.apply_discount(invoice.subtotal_cents, discount_percent)`.
4. `billing/refunds.py:10` — reject non-positive amounts: `if cents <= 0 or cents > config.MAX_REFUND_CENTS:`.
5. `billing/api.py:12` / `billing/refunds.py:12` — after reading `payments.py`, standardize on one payment key (`total_cents` vs `amount_cents`) and one customer key (`customer` vs `customer_id`).

```diff
- return role == "admin" or "billing"
+ return role in ("admin", "billing")
```
```diff
-    def total_cents(self) -> int:
-        return self.subtotal_cents
+    def total_cents(self) -> int:
+        discounted = self.subtotal_cents * (100 - self.discount_percent) / 100
+        return int(discounted) + self.tax_cents
```
```diff
-    if cents > config.MAX_REFUND_CENTS:
+    if cents <= 0 or cents > config.MAX_REFUND_CENTS:
```
