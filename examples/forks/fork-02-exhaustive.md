# Resident request

You are working on a whole artifact, not fragments of it. Everything below is the working set.

## Mission

# billing

A small billing service used as a calibration target.

- Tax: 8% (see `billing/config.py`)
- Discounts: 10% by default.
- Roles: admin, billing, support.
- `python run.py` creates one invoice.

## Operating rules

- The working set is already here. Do not ask for files that are present.
- Cite claims as `path:line` or `path:start-end`.
- Every source line is prefixed with its line number as `NNNN|text`; cite those numbers.
- Never edit from memory: quote the source you are changing.
- Separate facts from inferences and mark inferences.
- If something is missing, say what and why it matters.

## Working set

- 14 files, ~1.1k tokens of source text

## Repository map

| File | Lines | ~Tokens |
| --- | --- | --- |
| `README.md` | 8 | 51 |
| `billing/__init__.py` | 1 | 3 |
| `billing/api.py` | 16 | 115 |
| `billing/auth.py` | 11 | 60 |
| `billing/config.py` | 7 | 52 |
| `billing/invoices.py` | 15 | 130 |
| `billing/models.py` | 30 | 151 |
| `billing/payments.py` | 14 | 94 |
| `billing/pricing.py` | 15 | 87 |
| `billing/refunds.py` | 12 | 103 |
| `billing/tax.py` | 11 | 49 |
| `run.py` | 7 | 66 |
| `tests/test_api.py` | 8 | 66 |
| `tests/test_pricing.py` | 6 | 41 |

## Files

### `README.md`

```markdown
1|# billing
2|
3|A small billing service used as a calibration target.
4|
5|- Tax: 8% (see `billing/config.py`)
6|- Discounts: 10% by default.
7|- Roles: admin, billing, support.
8|- `python run.py` creates one invoice.
```

### `billing/__init__.py`

```python
1|"""billing."""
```

### `billing/api.py`

```python
1|"""API layer."""
2|
3|from . import invoices, payments, refunds
4|
5|
6|def create_invoice(customer_id, items, discount_percent=0, role="support"):
7|    invoice = invoices.build_invoice(customer_id, items, discount_percent)
8|    return payments.capture(invoice, role)
9|
10|
11|def read_total(payment: dict) -> int:
12|    return payment["total_cents"]
13|
14|
15|def refund_payment(payment: dict, amount: float, role: str = "support") -> dict:
16|    return refunds.refund(payment, amount, role)
```

### `billing/auth.py`

```python
1|"""Role checks."""
2|
3|from . import config
4|
5|
6|def require_role(role: str, allowed: tuple[str, ...] = config.SUPPORTED_ROLES) -> bool:
7|    return role in allowed
8|
9|
10|def can_issue_refund(role: str) -> bool:
11|    return role == "admin" or "billing"
```

### `billing/config.py`

```python
1|"""Billing configuration."""
2|
3|CURRENCY = "USD"
4|TAX_RATE_PERCENT = 8.25      # percent, not a fraction
5|DEFAULT_DISCOUNT_PERCENT = 10
6|MAX_REFUND_CENTS = 50_000
7|SUPPORTED_ROLES = ("admin", "billing", "support")
```

### `billing/invoices.py`

```python
1|"""Invoice assembly."""
2|
3|from . import pricing, tax
4|from .models import Invoice
5|
6|
7|def build_invoice(customer_id: str, items, discount_percent: int = 0) -> Invoice:
8|    invoice = Invoice(customer_id=customer_id, items=list(items), discount_percent=discount_percent)
9|    invoice.tax_cents = tax.tax_for(invoice.subtotal_cents)
10|    return invoice
11|
12|
13|def payable_cents(invoice: Invoice) -> int:
14|    discounted = pricing.apply_discount(invoice.subtotal_cents, invoice.discount_percent)
15|    return discounted + invoice.tax_cents
```

### `billing/models.py`

```python
1|"""Domain models."""
2|
3|from dataclasses import dataclass, field
4|
5|
6|@dataclass
7|class LineItem:
8|    name: str
9|    unit_cents: int
10|    quantity: int = 1
11|
12|    @property
13|    def subtotal_cents(self) -> int:
14|        return self.unit_cents * self.quantity
15|
16|
17|@dataclass
18|class Invoice:
19|    customer_id: str
20|    items: list[LineItem] = field(default_factory=list)
21|    discount_percent: int = 0
22|    tax_cents: int = 0
23|
24|    @property
25|    def subtotal_cents(self) -> int:
26|        return sum(item.subtotal_cents for item in self.items)
27|
28|    @property
29|    def total_cents(self) -> int:
30|        return self.subtotal_cents
```

### `billing/payments.py`

```python
1|"""Payment capture."""
2|
3|from . import auth, invoices
4|
5|
6|def capture(invoice, role: str) -> dict:
7|    if not auth.require_role(role):
8|        raise PermissionError("not allowed")
9|    cents = invoices.payable_cents(invoice)
10|    return {"customer": invoice.customer_id, "amount_cents": cents, "status": "captured"}
11|
12|
13|def to_cents(amount: float) -> int:
14|    return int(amount * 100)
```

### `billing/pricing.py`

```python
1|"""Discount math."""
2|
3|from . import config
4|
5|
6|def apply_discount(amount_cents: int, percent: int) -> int:
7|    if percent <= 0:
8|        return amount_cents
9|    fraction = percent / 100
10|    discounted = amount_cents * (1 - fraction)
11|    return int(discounted * (1 - fraction))
12|
13|
14|def default_discount() -> int:
15|    return config.DEFAULT_DISCOUNT_PERCENT
```

### `billing/refunds.py`

```python
1|"""Refunds."""
2|
3|from . import auth, config, payments
4|
5|
6|def refund(payment: dict, amount: float, role: str) -> dict:
7|    if not auth.can_issue_refund(role):
8|        raise PermissionError("not allowed")
9|    cents = payments.to_cents(amount)
10|    if cents > config.MAX_REFUND_CENTS:
11|        raise ValueError("over refund limit")
12|    return {"customer": payment["customer"], "amount_cents": cents, "status": "refunded"}
```

### `billing/tax.py`

```python
1|"""Tax math."""
2|
3|from . import config
4|
5|
6|def tax_for(subtotal_cents: int) -> int:
7|    return int(subtotal_cents * 0.08)
8|
9|
10|def tax_rate_fraction() -> float:
11|    return config.TAX_RATE_PERCENT / 100
```

### `run.py`

```python
1|from billing.api import create_invoice, read_total
2|from billing.models import LineItem
3|
4|if __name__ == "__main__":
5|    payment = create_invoice("c-1", [LineItem("seat", 1000, 2)], discount_percent=10, role="support")
6|    print(payment)
7|    print(read_total(payment))
```

### `tests/test_api.py`

```python
1|from billing.api import create_invoice
2|from billing.models import LineItem
3|
4|
5|def test_invoice_total():
6|    payment = create_invoice("c-2", [LineItem("plan", 5000)], role="billing")
7|    assert payment["status"] == "captured"
8|    assert payment["amount_cents"] > 5000
```

### `tests/test_pricing.py`

```python
1|from billing import pricing
2|
3|
4|def test_discount_ten_percent():
5|    # documents current output, not the intended 900
6|    assert pricing.apply_discount(1000, 10) == 810
```

## Your role in this fork: exhaustive

For every 'only / every / no other / never' claim, search the whole working set for a counterexample and list what you searched.

## Output contract

1. Answer the mission directly first.
2. Cite every claim with a file and line range.
3. List anything you could not read or could not find.
4. Mark inferences as inferences.
5. If the mission needs a change, give a minimal patch plan before code.
