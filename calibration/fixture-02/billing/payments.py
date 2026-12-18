"""Payment capture."""

from . import auth, invoices


def capture(invoice, role: str) -> dict:
    if not auth.require_role(role):
        raise PermissionError("not allowed")
    cents = invoices.payable_cents(invoice)
    return {"customer": invoice.customer_id, "amount_cents": cents, "status": "captured"}


def to_cents(amount: float) -> int:
    return int(amount * 100)
