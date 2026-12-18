"""Discount math."""

from . import config


def apply_discount(amount_cents: int, percent: int) -> int:
    if percent <= 0:
        return amount_cents
    fraction = percent / 100
    discounted = amount_cents * (1 - fraction)
    return int(discounted * (1 - fraction))


def default_discount() -> int:
    return config.DEFAULT_DISCOUNT_PERCENT
