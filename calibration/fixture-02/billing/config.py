"""Billing configuration."""

CURRENCY = "USD"
TAX_RATE_PERCENT = 8.25      # percent, not a fraction
DEFAULT_DISCOUNT_PERCENT = 10
MAX_REFUND_CENTS = 50_000
SUPPORTED_ROLES = ("admin", "billing", "support")
