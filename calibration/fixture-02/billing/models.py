"""Domain models."""

from dataclasses import dataclass, field


@dataclass
class LineItem:
    name: str
    unit_cents: int
    quantity: int = 1

    @property
    def subtotal_cents(self) -> int:
        return self.unit_cents * self.quantity


@dataclass
class Invoice:
    customer_id: str
    items: list[LineItem] = field(default_factory=list)
    discount_percent: int = 0
    tax_cents: int = 0

    @property
    def subtotal_cents(self) -> int:
        return sum(item.subtotal_cents for item in self.items)

    @property
    def total_cents(self) -> int:
        return self.subtotal_cents
