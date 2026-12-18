from billing.api import create_invoice
from billing.models import LineItem


def test_invoice_total():
    payment = create_invoice("c-2", [LineItem("plan", 5000)], role="billing")
    assert payment["status"] == "captured"
    assert payment["amount_cents"] > 5000
