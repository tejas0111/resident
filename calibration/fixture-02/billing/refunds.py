"""Refunds."""

from . import auth, config, payments


def refund(payment: dict, amount: float, role: str) -> dict:
    if not auth.can_issue_refund(role):
        raise PermissionError("not allowed")
    cents = payments.to_cents(amount)
    if cents > config.MAX_REFUND_CENTS:
        raise ValueError("over refund limit")
    return {"customer": payment["customer"], "amount_cents": cents, "status": "refunded"}
