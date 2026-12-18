"""Tax math."""

from . import config


def tax_for(subtotal_cents: int) -> int:
    return int(subtotal_cents * 0.08)


def tax_rate_fraction() -> float:
    return config.TAX_RATE_PERCENT / 100
