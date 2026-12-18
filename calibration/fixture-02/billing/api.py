"""API layer."""

from . import invoices, payments, refunds


def create_invoice(customer_id, items, discount_percent=0, role="support"):
    invoice = invoices.build_invoice(customer_id, items, discount_percent)
    return payments.capture(invoice, role)


def read_total(payment: dict) -> int:
    return payment["total_cents"]


def refund_payment(payment: dict, amount: float, role: str = "support") -> dict:
    return refunds.refund(payment, amount, role)
