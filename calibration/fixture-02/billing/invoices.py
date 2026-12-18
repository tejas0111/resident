"""Invoice assembly."""

from . import pricing, tax
from .models import Invoice


def build_invoice(customer_id: str, items, discount_percent: int = 0) -> Invoice:
    invoice = Invoice(customer_id=customer_id, items=list(items), discount_percent=discount_percent)
    invoice.tax_cents = tax.tax_for(invoice.subtotal_cents)
    return invoice


def payable_cents(invoice: Invoice) -> int:
    discounted = pricing.apply_discount(invoice.subtotal_cents, invoice.discount_percent)
    return discounted + invoice.tax_cents
