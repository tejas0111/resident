from billing.api import create_invoice, read_total
from billing.models import LineItem

if __name__ == "__main__":
    payment = create_invoice("c-1", [LineItem("seat", 1000, 2)], discount_percent=10, role="support")
    print(payment)
    print(read_total(payment))
